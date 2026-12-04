#!/usr/bin/env bash
# CI 和镜像发布共用同一套容器与 HTTP 冒烟检查。
set -Eeuo pipefail
[[ $# == 1 ]] || { printf '参数：IMAGE_REF\n' >&2; exit 1; }
image_ref=$1
container="learn-vue-smoke-${GITHUB_RUN_ID:-local}-${GITHUB_RUN_ATTEMPT:-1}"
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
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

docker run --detach --pull never --name "$container" --publish 127.0.0.1::80 "$image_ref" >/dev/null
healthy=0
for (( attempt=1; attempt<=30; attempt++ )); do
  if [[ "$(docker inspect --format '{{.State.Health.Status}}' "$container")" == healthy ]]; then
    healthy=1
    break
  fi
  sleep 2
done
[[ "$healthy" == 1 ]] || { printf '容器未达到 healthy 状态\n' >&2; exit 1; }
address=$(docker port "$container" 80/tcp)
python3 "$script_dir/check-site.py" "http://$address"
