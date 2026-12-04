#!/usr/bin/env bash
# 在服务器上执行；compose.yml 和 image.tar.gz 必须与本脚本一同上传。
set -Eeuo pipefail
umask 077

fail() {
  printf '发布失败：%s\n' "$*" >&2
  exit 1
}

[[ $# == 5 ]] || fail '参数：IMAGE_REF RELEASE_ID SOURCE_SHA CI_RUN_NUMBER ARCHIVE_SHA256'
image_ref=$1
release_id=$2
source_sha=$3
ci_run_number=$4
archive_sha256=$5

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
bundle_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
[[ -f "$bundle_dir/compose.yml" ]] || fail '缺少 compose.yml'
[[ -s "$bundle_dir/image.tar.gz" ]] || fail '缺少镜像归档 image.tar.gz'

for command_name in docker curl flock sha256sum; do
  command -v "$command_name" >/dev/null || fail "缺少命令：$command_name"
done
docker compose version >/dev/null
mkdir -p "$deploy_root/releases"
exec 9>"$deploy_root/deploy.lock"
flock -w 120 9 || fail '等待服务器发布锁超时'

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
  if (( ci_run_number < previous_number )); then
    printf '跳过过期 CI：%s < %s\n' "$ci_run_number" "$previous_number"
    exit 0
  fi
fi

release_dir="$deploy_root/releases/$release_id"
# 不覆盖已有版本；GitHub 重跑会产生新的 run_attempt。
mkdir "$release_dir" || fail '发布编号已存在，请重新运行 CI/CD 以取得新编号'
cp "$bundle_dir/compose.yml" "$release_dir/compose.yml"
printf '%s\n' "$image_ref" > "$release_dir/image-ref"
printf '%s\n' "$source_sha" > "$release_dir/source-sha"
printf '%s\n' "$ci_run_number" > "$release_dir/ci-run-number"
printf '%s\n' "$archive_sha256" > "$release_dir/archive-sha256"

compose() {
  local directory=$1 ref
  shift
  IFS= read -r ref < "$directory/image-ref"
  IMAGE_REF="$ref" docker compose \
    --project-name learn-vue --project-directory "$deploy_root" \
    --file "$directory/compose.yml" "$@"
}

wait_healthy() {
  local directory=$1 expected container status actual html attempt
  IFS= read -r expected < "$directory/image-ref"
  for (( attempt=1; attempt<=health_attempts; attempt++ )); do
    container=$(compose "$directory" ps -q web) || container=''
    if [[ -n "$container" ]]; then
      actual=$(docker inspect --format '{{.Image}}' "$container") || actual=''
      status=$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{end}}' "$container") || status=''
      if [[ "$actual" == "$expected" && "$status" == healthy ]]; then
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

changing=0
finish() {
  local result=$? committed_id=''
  trap - EXIT HUP INT TERM
  # 原子提交后收到信号时，线上与成功记录已经一致，不能再回滚到旧版。
  if (( changing )) && [[ -f "$state_file" ]]; then
    IFS= read -r committed_id < "$state_file" || true
    [[ "$committed_id" != "$release_id" ]] || changing=0
  fi
  if (( changing )); then
    # 从 up 开始，任何失败或可捕获的中断都触发恢复；校验或加载失败不动线上。
    set +e
    compose "$release_dir" logs --tail 80 web >&2
    if [[ -n "$previous_dir" ]]; then
      printf '恢复上一成功版本：%s\n' "$previous_id" >&2
      if compose "$previous_dir" up -d --no-build --pull never web && wait_healthy "$previous_dir"; then
        printf '回滚成功；本次发布仍标记为失败\n' >&2
      else
        printf '严重错误：回滚失败，需要人工恢复；成功版本记录未改写\n' >&2
      fi
    else
      printf '首次发布失败，无历史版本；停止故障服务\n' >&2
      compose "$release_dir" stop web || printf '停止故障服务失败，需要人工处理\n' >&2
    fi
    (( result != 0 )) || result=1
  fi
  exit "$result"
}
trap finish EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

compose "$release_dir" config --quiet
# 加载前校验传输内容，加载后校验本地镜像身份；服务器无需访问镜像仓库。
actual_checksum=$(sha256sum "$bundle_dir/image.tar.gz")
[[ "${actual_checksum%% *}" == "$archive_sha256" ]] || fail '镜像归档校验失败，保留当前服务'
docker load --input "$bundle_dir/image.tar.gz"
loaded_id=$(docker image inspect --format '{{.Id}}' "$image_ref")
[[ "$loaded_id" == "$image_ref" ]] || fail '加载后的镜像 ID 不匹配，保留当前服务'
platform=$(docker image inspect --format '{{.Os}}/{{.Architecture}}' "$image_ref")
[[ "$platform" == linux/amd64 ]] || fail '镜像平台必须为 linux/amd64'
changing=1
compose "$release_dir" up -d --no-build --pull never web
wait_healthy "$release_dir"

# 单次原子替换同时保存当前与前两次成功记录；对应配置和镜像均不自动清理。
{
  printf '%s\n' "$release_id"
  if [[ -f "$state_file" ]]; then
    head -n 2 "$state_file"
  fi
} > "$deploy_root/.successful-releases-$release_id"
mv -f "$deploy_root/.successful-releases-$release_id" "$state_file"
changing=0
printf '发布成功：%s（源码 %s，镜像 %s）\n' "$release_id" "$source_sha" "$image_ref"
