#!/usr/bin/env bash
# CI 和镜像发布共用同一套容器与 HTTP 冒烟检查。
set -Eeuo pipefail
[[ $# == 1 ]] || { printf '参数：IMAGE_REF\n' >&2; exit 1; }
image_ref=$1
# 运行编号和重试次数用于区分测试容器，本地手动运行时使用默认名称。
container="learn-vue-smoke-${GITHUB_RUN_ID:-local}-${GITHUB_RUN_ATTEMPT:-1}"
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
# 无论成功或失败都移除临时容器；失败时先打印日志，并保留原始退出码。
cleanup() {
  local result=$?
  trap - EXIT
  if (( result != 0 )); then
    docker logs "$container" >&2 || true
  fi
  docker rm --force "$container" >/dev/null || true
  exit "$result"
}
trap cleanup EXIT

# 只测试已经构建或加载的本地镜像；绑定回环地址的随机端口，避免占用宿主机 80。
docker run --detach --pull never --name "$container" --publish 127.0.0.1::80 "$image_ref" >/dev/null
# 先等待 Docker HEALTHCHECK 就绪，再进行应用层检查，最多轮询 30 次。
healthy=0
for (( attempt=1; attempt<=30; attempt++ )); do
  if [[ "$(docker inspect --format '{{.State.Health.Status}}' "$container")" == healthy ]]; then
    healthy=1
    break
  fi
  sleep 2
done
[[ "$healthy" == 1 ]] || { printf '容器未达到 healthy 状态\n' >&2; exit 1; }
# 查询 Docker 实际分配的端口，交由 Python 检查资源、路由及缓存策略。
address=$(docker port "$container" 80/tcp)
python3 "$script_dir/check-site.py" "http://$address"
