#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
OFFLINE_SOURCE="${REPO_ROOT}/offline"
APP_VERSION="${APP_VERSION:-0.9.0}"
BUILD_TIME="${BUILD_TIME:-$(date -u +"%Y-%m-%dT%H:%M:%SZ")}"
STAMP="$(date -u +"%Y%m%dT%H%M%SZ")"
DEFAULT_OUTPUT="${REPO_ROOT}/dist/yenz-studio-offline-${APP_VERSION}-${STAMP}"

required_files=(
  "${OFFLINE_SOURCE}/docker-compose.offline.yml"
  "${OFFLINE_SOURCE}/.env.offline.template"
  "${OFFLINE_SOURCE}/install-offline.sh"
  "${OFFLINE_SOURCE}/README-OFFLINE.md"
)

check_sources() {
  local source_file
  for source_file in "${required_files[@]}"; do
    if [[ ! -f "${source_file}" ]]; then
      echo "缺少离线交付源文件：${source_file}" >&2
      exit 1
    fi
  done
  bash -n "${SCRIPT_DIR}/export-offline-bundle.sh"
  bash -n "${OFFLINE_SOURCE}/install-offline.sh"
  grep -q "__APP_VERSION__" "${OFFLINE_SOURCE}/.env.offline.template"
  grep -q "__BUILD_TIME__" "${OFFLINE_SOURCE}/.env.offline.template"
  echo "离线交付源文件与 Shell 语法检查通过"
}

if [[ "${1:-}" == "--check" ]]; then
  check_sources
  exit 0
fi
if [[ "${1:-}" == "--help" ]]; then
  echo "用法：$0 [输出目录]"
  echo "      $0 --check"
  exit 0
fi

check_sources >/dev/null

if ! command -v docker >/dev/null 2>&1; then
  echo "未找到 Docker，无法构建离线镜像包" >&2
  exit 1
fi
if ! docker compose version >/dev/null 2>&1; then
  echo "未找到 Docker Compose v2，无法构建离线镜像包" >&2
  exit 1
fi

OUTPUT_INPUT="${1:-${DEFAULT_OUTPUT}}"
mkdir -p "$(dirname "${OUTPUT_INPUT}")"
OUTPUT_DIR="$(cd "$(dirname "${OUTPUT_INPUT}")" && pwd)/$(basename "${OUTPUT_INPUT}")"
if [[ "${OUTPUT_DIR}" == "/" || "${OUTPUT_DIR}" == "${HOME}" ]]; then
  echo "拒绝使用过于宽泛的输出目录：${OUTPUT_DIR}" >&2
  exit 1
fi
if [[ -e "${OUTPUT_DIR}" || -e "${OUTPUT_DIR}.tar.gz" ]]; then
  echo "输出目标已存在，不会覆盖：${OUTPUT_DIR}" >&2
  exit 1
fi

WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/yenz-offline.XXXXXX")"
cleanup() {
  rm -rf "${WORK_DIR}"
}
trap cleanup EXIT
BUNDLE_DIR="${WORK_DIR}/bundle"
mkdir -p "${BUNDLE_DIR}/images"

echo "[1/6] 构建 Yenz Studio API 与 Web 镜像"
(
  cd "${REPO_ROOT}"
  API_PUBLIC_URL="${API_PUBLIC_URL:-http://localhost:8000}" docker compose build api web
)

API_IMAGE="yenz-studio-api:latest"
WEB_IMAGE="yenz-studio-web:latest"
if ! docker image inspect "${API_IMAGE}" >/dev/null 2>&1 \
  || ! docker image inspect "${WEB_IMAGE}" >/dev/null 2>&1; then
  echo "未找到 Compose 构建后的 API 或 Web 镜像" >&2
  exit 1
fi
docker image tag "${API_IMAGE}" "yenz-studio/api:${APP_VERSION}"
docker image tag "${WEB_IMAGE}" "yenz-studio/web:${APP_VERSION}"

echo "[2/6] 拉取固定版本基础服务镜像"
docker pull "postgres:17.5-alpine"
docker pull "redis:7.4.2-alpine"

echo "[3/6] 导出 Docker 镜像 tar"
docker image save \
  --output "${BUNDLE_DIR}/images/yenz-studio-images.tar" \
  "yenz-studio/api:${APP_VERSION}" \
  "yenz-studio/web:${APP_VERSION}" \
  "postgres:17.5-alpine" \
  "redis:7.4.2-alpine"

echo "[4/6] 组装配置、初始化脚本和离线文档"
cp "${OFFLINE_SOURCE}/docker-compose.offline.yml" "${BUNDLE_DIR}/"
cp "${OFFLINE_SOURCE}/install-offline.sh" "${BUNDLE_DIR}/"
cp "${OFFLINE_SOURCE}/README-OFFLINE.md" "${BUNDLE_DIR}/"
cp "${OFFLINE_SOURCE}/.env.offline.template" "${BUNDLE_DIR}/.env.template"
sed -i.bak \
  -e "s/__APP_VERSION__/${APP_VERSION}/g" \
  -e "s/__BUILD_TIME__/${BUILD_TIME}/g" \
  "${BUNDLE_DIR}/.env.template"
rm "${BUNDLE_DIR}/.env.template.bak"
chmod +x "${BUNDLE_DIR}/install-offline.sh"

echo "[5/6] 生成完整性清单"
(
  cd "${BUNDLE_DIR}"
  shasum -a 256 \
    images/yenz-studio-images.tar \
    docker-compose.offline.yml \
    .env.template \
    install-offline.sh \
    README-OFFLINE.md > SHA256SUMS
)

mv "${BUNDLE_DIR}" "${OUTPUT_DIR}"
tar -czf "${OUTPUT_DIR}.tar.gz" -C "$(dirname "${OUTPUT_DIR}")" "$(basename "${OUTPUT_DIR}")"

echo "[6/6] 离线包导出完成"
echo "目录：${OUTPUT_DIR}"
echo "压缩包：${OUTPUT_DIR}.tar.gz"
