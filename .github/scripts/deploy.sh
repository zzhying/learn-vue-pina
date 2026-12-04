#!/usr/bin/env bash
# 在服务器上执行；总是上传 compose.yml，仅归档模式需要 image.tar.gz。
# 未处理的失败、未定义变量或管道失败会中止发布；新建文件默认仅当前用户可访问。
set -Eeuo pipefail
umask 077

fail() {
  printf '发布失败：%s\n' "$*" >&2
  exit 1
}

verify_image() {
  local loaded_id platform
  loaded_id=$(docker image inspect --format '{{.Id}}' "$image_ref") || fail '镜像不存在或无法读取，请重试发布'
  [[ "$loaded_id" == "$image_ref" ]] || fail '镜像 ID 不匹配，保留当前服务'
  platform=$(docker image inspect --format '{{.Os}}/{{.Architecture}}' "$image_ref")
  [[ "$platform" == linux/amd64 ]] || fail '镜像平台必须为 linux/amd64'
}

# 探测只输出协议值；SSH、Docker 服务或身份校验失败不能被当作缓存命中。
if [[ "${1:-}" == --probe ]]; then
  [[ $# == 2 && "$2" =~ ^sha256:[a-f0-9]{64}$ ]] || fail '探测必须使用完整 sha256 镜像 ID'
  image_ref=$2
  if docker image inspect --format '{{.Id}}' "$image_ref" >/dev/null 2>&1; then
    verify_image
    printf 'cached\n'
  else
    docker info >/dev/null || fail 'Docker 服务不可用，无法探测镜像'
    printf 'archive\n'
  fi
  exit 0
fi

started_at=$SECONDS
stage_name=''
stage_started=$SECONDS
end_stage() {
  local result=$1
  if [[ -n "$stage_name" ]]; then
    printf '[服务器][结束] %s：%ss，退出码 %s\n' "$stage_name" "$((SECONDS - stage_started))" "$result"
    stage_name=''
  fi
}
begin_stage() {
  end_stage 0
  stage_name=$1
  stage_started=$SECONDS
  printf '[服务器][开始] %s\n' "$stage_name"
}
report_exit() {
  end_stage "$1"
  printf '[服务器][总耗时] %ss，退出码 %s\n' "$((SECONDS - started_at))" "$1"
}
trap 'report_exit "$?"' EXIT
begin_stage '参数与环境检查'

# 前五个参数保持兼容；第六个参数显式选择归档或缓存，不能因归档缺失而隐式跳过校验。
[[ $# == 5 || $# == 6 ]] || fail '参数：IMAGE_REF RELEASE_ID SOURCE_SHA CI_RUN_NUMBER ARCHIVE_SHA256 [archive|cached]'
image_ref=$1
release_id=$2
source_sha=$3
ci_run_number=$4
archive_sha256=$5
delivery_mode=${6:-archive}
[[ "$delivery_mode" == archive || "$delivery_mode" == cached ]] || fail '镜像交付模式无效'

# 使用 Docker 本地 image ID，不是镜像仓库的 manifest digest 或可变标签。
[[ "$image_ref" =~ ^sha256:[a-f0-9]{64}$ ]] || fail '必须使用完整 sha256 镜像 ID'
[[ "$archive_sha256" =~ ^[a-f0-9]{64}$ ]] || fail '归档 SHA-256 格式无效'
[[ "$release_id" =~ ^[0-9]{1,20}-[0-9]{1,6}$ ]] || fail '发布编号格式无效'
[[ "$source_sha" =~ ^[a-f0-9]{40}$ ]] || fail '源码 SHA 格式无效'
[[ "$ci_run_number" =~ ^[1-9][0-9]{0,12}$ ]] || fail 'CI 序号格式无效'

# 默认路径固定；目录和等待参数可覆盖，供隔离测试使用。
deploy_root=${DEPLOY_ROOT:-/opt/learn-vue}
health_attempts=${DEPLOY_HEALTH_ATTEMPTS:-30}
health_interval=${DEPLOY_HEALTH_INTERVAL:-2}
[[ "$deploy_root" == /* && "$deploy_root" != / ]] || fail '发布目录必须是非根目录的绝对路径'
[[ "$health_attempts" =~ ^[1-9][0-9]?$ ]] || fail '健康检查次数无效'
[[ "$health_interval" =~ ^[0-9]$ ]] || fail '健康检查间隔无效'
# 以脚本所在目录寻找交付文件，避免 SSH 登录后的工作目录影响文件定位。
bundle_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
[[ -f "$bundle_dir/compose.yml" ]] || fail '缺少 compose.yml'
if [[ "$delivery_mode" == archive ]]; then
  [[ -s "$bundle_dir/image.tar.gz" ]] || fail '缺少镜像归档 image.tar.gz'
fi

# 提前确认服务器具备所需工具及 Compose 插件，缺失时不进入服务切换阶段。
for command_name in docker curl flock sha256sum; do
  command -v "$command_name" >/dev/null || fail "缺少命令：$command_name"
done
docker compose version >/dev/null
mkdir -p "$deploy_root/releases"
# 文件描述符 9 在整个进程存活期间持锁，使不同发布进程串行执行，退出时自动释放。
# GitHub 并发组约束工作流，这把服务器锁还可覆盖直接调用脚本的发布。
exec 9>"$deploy_root/deploy.lock"
begin_stage '等待发布锁'
flock -w 120 9 || fail '等待服务器发布锁超时'
begin_stage '准备版本配置'

# 成功记录按新到旧排列，首行是回滚目标；失败的版本目录不作为恢复依据。
state_file="$deploy_root/successful-releases"
previous_id=''
previous_dir=''
if [[ -f "$state_file" ]]; then
  IFS= read -r previous_id < "$state_file"
  [[ "$previous_id" =~ ^[0-9]{1,20}-[0-9]{1,6}$ ]] || fail '成功版本记录已损坏'
  previous_dir="$deploy_root/releases/$previous_id"
  [[ -f "$previous_dir/compose.yml" && -f "$previous_dir/image-ref" ]] || fail '上一版本文件不完整'
  IFS= read -r previous_number < "$previous_dir/ci-run-number"
  [[ "$previous_number" =~ ^[1-9][0-9]{0,12}$ ]] || fail '上一版本 CI 序号已损坏'
  # 仅拒绝更旧的 CI；相同 CI 序号允许使用新的发布编号重试。
  if (( ci_run_number < previous_number )); then
    printf '跳过过期 CI：%s < %s\n' "$ci_run_number" "$previous_number"
    exit 0
  fi
fi

release_dir="$deploy_root/releases/$release_id"
# 不覆盖已有版本；GitHub 重跑会产生新的 run_attempt。
mkdir "$release_dir" || fail '发布编号已存在，请重新运行 CI/CD 以取得新编号'
# 镜像和 Compose 配置作为一组版本快照保存，回滚时不能混用新配置与旧镜像。
cp "$bundle_dir/compose.yml" "$release_dir/compose.yml"
printf '%s\n' "$image_ref" > "$release_dir/image-ref"
printf '%s\n' "$source_sha" > "$release_dir/source-sha"
printf '%s\n' "$ci_run_number" > "$release_dir/ci-run-number"
printf '%s\n' "$archive_sha256" > "$release_dir/archive-sha256"
printf '%s\n' "$delivery_mode" > "$release_dir/image-delivery"

# 固定项目名保证新旧版本操作同一个服务，从指定版本目录读取镜像和配置。
compose() {
  local directory=$1 ref
  shift
  IFS= read -r ref < "$directory/image-ref"
  IMAGE_REF="$ref" docker compose \
    --project-name learn-vue --project-directory "$deploy_root" \
    --file "$directory/compose.yml" "$@"
}

# 同时验证实际镜像、容器健康状态和宿主机首页，避免旧容器或错误页面造成假成功。
wait_healthy() {
  local directory=$1 expected container status actual html attempt
  IFS= read -r expected < "$directory/image-ref"
  for (( attempt=1; attempt<=health_attempts; attempt++ )); do
    container=$(compose "$directory" ps -q web) || container=''
    if [[ -n "$container" ]]; then
      actual=$(docker inspect --format '{{.Image}}' "$container") || actual=''
      status=$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{end}}' "$container") || status=''
      if [[ "$actual" == "$expected" && "$status" == healthy ]]; then
        # 绕过代理直连宿主机 80 端口，检查 Compose 映射后的入口而非仅检查容器内部。
        if html=$(curl --fail --silent --show-error --noproxy '*' \
          --connect-timeout 3 --max-time 5 http://127.0.0.1/); then
          [[ "$html" == *'id="app"'* ]] && return 0
        fi
      fi
    fi
    sleep "$health_interval"
  done
  printf '版本 %s 未通过镜像、容器健康状态及首页检查\n' "${directory##*/}" >&2
  return 1
}

# 只有开始切换线上服务后才需要恢复；原子提交成功记录后清除此标记。
changing=0
finish() {
  # 首先保存原始退出码，再移除陷阱，防止清理中的退出或信号重复触发恢复。
  local result=$? committed_id='' recovery_result=0
  trap - EXIT HUP INT TERM
  # 计时日志失败同样不能阻止回滚或改写原始退出码。
  set +e
  end_stage "$result"
  # 原子提交后收到信号时，线上与成功记录已经一致，不能再回滚到旧版。
  if (( changing )) && [[ -f "$state_file" ]]; then
    IFS= read -r committed_id < "$state_file" || true
    [[ "$committed_id" != "$release_id" ]] || changing=0
  fi
  if (( changing )); then
    # 从 up 开始，任何失败或可捕获的中断都触发恢复；校验或加载失败不动线上。
    # 恢复流程尽力执行到底，日志收集或回滚失败不能提前掩盖原始发布失败。
    begin_stage '失败恢复'
    compose "$release_dir" logs --tail 80 web >&2
    if [[ -n "$previous_dir" ]]; then
      printf '恢复上一成功版本：%s\n' "$previous_id" >&2
      if compose "$previous_dir" up -d --no-build --pull never web && wait_healthy "$previous_dir"; then
        printf '回滚成功；本次发布仍标记为失败\n' >&2
      else
        recovery_result=1
        printf '严重错误：回滚失败，需要人工恢复；成功版本记录未改写\n' >&2
      fi
    else
      printf '首次发布失败，无历史版本；停止故障服务\n' >&2
      if ! compose "$release_dir" stop web; then
        recovery_result=1
        printf '停止故障服务失败，需要人工处理\n' >&2
      fi
    fi
    end_stage "$recovery_result"
    (( result != 0 )) || result=1
  fi
  report_exit "$result"
  exit "$result"
}
# 将可捕获信号转换成非零退出，由统一的 EXIT 处理器执行恢复；SIGKILL 无法捕获。
trap finish EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

compose "$release_dir" config --quiet
# 加载前校验传输内容，加载后校验本地镜像身份；服务器无需访问镜像仓库。
if [[ "$delivery_mode" == archive ]]; then
  begin_stage '归档 SHA-256 校验'
  actual_checksum=$(sha256sum "$bundle_dir/image.tar.gz")
  [[ "${actual_checksum%% *}" == "$archive_sha256" ]] || fail '镜像归档校验失败，保留当前服务'
  begin_stage '加载镜像'
  docker load --input "$bundle_dir/image.tar.gz"
else
  printf '复用服务器已有镜像，跳过归档传输与加载：%s\n' "$image_ref"
fi
# 在发布锁内重新检查；探测后镜像被清理时安全失败，不使用标签或其他镜像代替。
begin_stage '镜像身份与平台校验'
verify_image
begin_stage '启动服务'
# 必须在启动命令之前标记：即使命令部分执行后失败，也可能已经替换了旧容器。
changing=1
compose "$release_dir" up -d --no-build --pull never web
begin_stage '容器与首页健康检查'
wait_healthy "$release_dir"
begin_stage '提交成功记录'

# 单次原子替换同时保存当前与前两次成功记录；对应配置和镜像均不自动清理。
{
  printf '%s\n' "$release_id"
  if [[ -f "$state_file" ]]; then
    head -n 2 "$state_file"
  fi
} > "$deploy_root/.successful-releases-$release_id"
# 临时文件与记录位于同一目录，通过重命名一次提交，避免读到半写入的成功列表。
mv -f "$deploy_root/.successful-releases-$release_id" "$state_file"
changing=0
printf '发布成功：%s（源码 %s，镜像 %s）\n' "$release_id" "$source_sha" "$image_ref"
