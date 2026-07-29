# Yenz Studio 部署与运维

本文适用于联网 Docker Compose 部署和 `scripts/export-offline-bundle.sh` 生成的离线包。
生产环境必须使用独立高强度数据库密码和 `SECRET_KEY`，并在反向代理层终止 TLS。

## 资源需求

| 规模 | API | Web | PostgreSQL | Redis | 文件盘 | 适用范围 |
| --- | --- | --- | --- | --- | --- | --- |
| 演示/开发 | 2 vCPU / 2 GiB | 1 vCPU / 1 GiB | 2 vCPU / 2 GiB | 0.5 vCPU / 512 MiB | 20 GiB | 单团队、真实 DeepSeek |
| 小型生产 | 4 vCPU / 4 GiB | 2 vCPU / 2 GiB | 4 vCPU / 8 GiB | 1 vCPU / 1 GiB | 100 GiB | 约 50 并发运行 |
| 中型生产 | API 2×4 vCPU / 8 GiB | 2×2 vCPU / 2 GiB | 8 vCPU / 16 GiB | 2 vCPU / 4 GiB | 300 GiB 起 | 需压测后定容 |

CPU 和内存是起始建议，不是吞吐承诺。文档解析、并行 LLM 调用和运行历史保留周期会
显著影响容量。PostgreSQL、Redis 与上传卷必须使用持久盘；生产数据库应由企业备份
体系管理。建议预留至少 30% 磁盘空间用于迁移、备份和镜像切换。

支持 Docker Engine 26+ 与 Docker Compose v2。离线服务器不要求访问公网镜像仓库，
但 AI 能力仍必须能访问 DeepSeek，或由 `DEEPSEEK_BASE_URL` 指向企业内网中兼容
DeepSeek/OpenAI 协议的模型网关。完全隔离且没有模型网关的环境无法使用本版本。

## 联网部署

```bash
cp .env.example .env
docker compose up --build -d
docker compose ps
curl -fsS http://localhost:8000/health
```

API 启动命令在服务监听前执行 `alembic upgrade head` 和幂等 seed。生产环境建议固定
镜像摘要、关闭数据库和 Redis 的公网端口映射，并通过反向代理暴露 Web/API。

## 离线部署

在可联网且安装 Docker 的构建机执行：

```bash
./scripts/export-offline-bundle.sh
```

脚本构建 API/Web，拉取固定版本 PostgreSQL/Redis，将四个镜像导出到一个 tar，连同
`.env` 模板、Compose、初始化脚本、安装说明和 `SHA256SUMS` 一起打包。可用
`./scripts/export-offline-bundle.sh --check` 做不构建镜像的源文件检查。

将生成的 `.tar.gz` 通过受控介质复制到离线服务器并解压：

```bash
tar -xzf yenz-studio-offline-*.tar.gz
cd yenz-studio-offline-*
./install-offline.sh
```

第一次运行安装脚本会先校验全部交付物并加载镜像，再创建 `.env` 后退出。替换
`POSTGRES_PASSWORD`、`SECRET_KEY`，核对公开 URL 后再次运行；安装脚本不会覆盖已有
`.env`，并会等待真实 API 健康检查通过。

## 备份与恢复

备份必须同时覆盖 PostgreSQL 和上传文件；Redis 只承载事件/临时状态，不是 DSL 的事实
来源，但建议一并备份以便故障分析。以下命令以离线 Compose 文件为例：

```bash
mkdir -p backups
docker compose --env-file .env -f docker-compose.offline.yml exec -T postgres \
  pg_dump -U yenz -d yenz -Fc > backups/yenz-$(date +%Y%m%d-%H%M%S).dump
docker run --rm \
  -v yenz-studio-offline_yenz-files:/source:ro \
  -v "$PWD/backups:/backup" \
  alpine:3.21 tar -czf /backup/yenz-files.tar.gz -C /source .
```

恢复前应停止 API/Web 并确认目标库为空或已保留旧库快照：

```bash
docker compose --env-file .env -f docker-compose.offline.yml stop api web
docker compose --env-file .env -f docker-compose.offline.yml exec -T postgres \
  pg_restore -U yenz -d yenz --clean --if-exists < backups/yenz.dump
docker run --rm \
  -v yenz-studio-offline_yenz-files:/target \
  -v "$PWD/backups:/backup:ro" \
  alpine:3.21 tar -xzf /backup/yenz-files.tar.gz -C /target
docker compose --env-file .env -f docker-compose.offline.yml up -d
```

生产恢复必须先在隔离环境演练并核对版本 DAG、部署绑定、知识快照和运行审计。备份文件
可能包含企业文档和流程输入，应加密、限制访问并执行保留策略。

## 升级与回退

1. 备份 PostgreSQL 与文件卷，记录设置页中的当前版本和构建时间。
2. 在 staging 使用新包执行完整演示链和数据库迁移；迁移只能向前执行。
3. 生产节点加载新镜像，保留原镜像和旧离线包。
4. 将新包的 `.env.template` 与现有 `.env` 人工比较，保留密钥并补充新变量。
5. 使用新包的 Compose 执行 `up -d`；API 会运行 Alembic 升级。
6. 检查 `/health`、登录、版本/分支、待审批和三环境部署后再恢复流量。

应用镜像回退不等同于数据库降级。若新版本已执行不可逆迁移，必须恢复升级前数据库与
文件备份，再启动旧镜像；不要直接运行未经验证的 `alembic downgrade`。流程版本回滚
应使用产品内的环境回滚，它只追加部署记录，不改写数据库结构。

## 环境变量完整清单

| 变量 | 默认值 | 作用与注意事项 |
| --- | --- | --- |
| `APP_ENV` | `development` | 运行环境标识；生产设为 `production` |
| `APP_VERSION` | `0.8.0` | 设置页和 OpenAPI 展示的平台版本 |
| `BUILD_TIME` | `local-development` | 构建时间或构建 ID，建议 ISO 8601 UTC |
| `LICENSEE` | `Yenz Studio Community` | 设置页授权主体占位 |
| `LICENSE_EXPIRES_AT` | 空 | ISO 8601 到期时间；空表示永久有效 |
| `SECRET_KEY` | 开发占位值 | JWT 等服务端签名密钥；生产至少 32 位随机值 |
| `ENCRYPTION_KEY` | 空 | 工作区模型密钥加密材料；生产必须固定，变更前先轮换数据 |
| `DATABASE_URL` | `sqlite:///./storage/yenz.db` | SQLAlchemy URL；Compose 使用 PostgreSQL |
| `REDIS_URL` | `redis://localhost:6379/0` | 运行事件与状态通道 |
| `CORS_ORIGINS` | `http://localhost:3000` | 逗号分隔允许源，不要在生产使用 `*` |
| `STORAGE_DIR` | `./storage` | 上传文件和本地存储目录 |
| `MAX_UPLOAD_MB` | `20` | 单文件上传上限（MiB） |
| `WORKSPACE_RATE_LIMIT_PER_MINUTE` | `120` | 每工作区/来源每分钟 API 请求上限 |
| `DEEPSEEK_API_KEY` | 空 | 只在服务端读取，前端永不回显 |
| `DEEPSEEK_BASE_URL` | `https://api.deepseek.com` | OpenAI-compatible 模型端点 |
| `DEEPSEEK_MODEL` | `deepseek-v4-pro` | 复杂任务模型名 |
| `DEEPSEEK_FAST_MODEL` | `deepseek-v4-flash` | 快速任务模型名 |
| `DEEPSEEK_TIMEOUT_SECONDS` | `120` | 单次模型请求超时；长文建模建议至少 120 秒 |
| `MODELING_PASS_TIMEOUT_SECONDS` | `300` | 文档建模单趟总时限；超时后保留已有确认结果并允许只重试本趟 |
| `API_PORT` | `8000` | Compose 主机 API 端口 |
| `WEB_PORT` | `3000` | Compose 主机 Web 端口 |
| `API_PUBLIC_URL` | `http://localhost:8000` | 浏览器可访问的 API 基址；构建 Web 镜像时固化 |
| `WEB_PUBLIC_URL` | `http://localhost:3000` | CORS 和用户访问的 Web 地址 |
| `POSTGRES_DB` | `yenz` | 离线 Compose 数据库名 |
| `POSTGRES_USER` | `yenz` | 离线 Compose 数据库用户 |
| `POSTGRES_PASSWORD` | 无安全默认值 | 离线安装必填，不能保留模板值 |

模型 API Key 不应写入流程 DSL 或环境普通变量；流程环境变量用于业务配置，不承担密钥
管理。修改 `API_PUBLIC_URL` 后必须重新构建 Web 镜像，不能假设浏览器端 bundle 会读取
容器运行时变量。
