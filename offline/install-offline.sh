#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
COMPOSE_FILE="${SCRIPT_DIR}/docker-compose.offline.yml"
ENV_FILE="${SCRIPT_DIR}/.env"
TEMPLATE_FILE="${SCRIPT_DIR}/.env.template"
IMAGE_ARCHIVE="${SCRIPT_DIR}/images/yenz-studio-images.tar"

for command_name in docker shasum; do
  if ! command -v "${command_name}" >/dev/null 2>&1; then
    echo "缺少必需命令：${command_name}" >&2
    exit 1
  fi
done
if ! docker compose version >/dev/null 2>&1; then
  echo "需要 Docker Compose v2" >&2
  exit 1
fi

echo "[1/5] 校验离线包完整性"
(cd "${SCRIPT_DIR}" && shasum -a 256 -c SHA256SUMS)

echo "[2/5] 加载 Docker 镜像"
docker image load --input "${IMAGE_ARCHIVE}"

if [[ ! -f "${ENV_FILE}" ]]; then
  cp "${TEMPLATE_FILE}" "${ENV_FILE}"
  chmod 600 "${ENV_FILE}"
  echo "已生成 ${ENV_FILE}"
  echo "请修改 POSTGRES_PASSWORD 与 SECRET_KEY 后再次运行本脚本" >&2
  exit 2
fi

if grep -Eq '^(POSTGRES_PASSWORD=CHANGE_ME|SECRET_KEY=CHANGE_ME|DEEPSEEK_API_KEY=CHANGE_ME)' "${ENV_FILE}"; then
  echo ".env 仍包含默认密码、签名密钥或 DeepSeek API Key，请先替换后再安装" >&2
  exit 2
fi

echo "[3/5] 启动服务并自动执行 Alembic 迁移与初始化"
docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" up -d

echo "[4/5] 等待 API 健康"
healthy=0
for _ in $(seq 1 60); do
  if docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" \
    exec -T api curl -fsS http://localhost:8000/health >/dev/null 2>&1; then
    healthy=1
    break
  fi
  sleep 2
done
if [[ "${healthy}" -ne 1 ]]; then
  docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" ps
  echo "API 未在 120 秒内进入健康状态" >&2
  exit 1
fi

echo "[5/5] 安装完成"
WEB_PORT="$(sed -n 's/^WEB_PORT=//p' "${ENV_FILE}" | tail -1)"
API_PORT="$(sed -n 's/^API_PORT=//p' "${ENV_FILE}" | tail -1)"
echo "产品页面：http://localhost:${WEB_PORT:-3000}"
echo "API 健康：http://localhost:${API_PORT:-8000}/health"
