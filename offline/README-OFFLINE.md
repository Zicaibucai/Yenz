# Yenz Studio 离线安装包

此目录包含 API、Web、PostgreSQL、Redis 四个 Docker 镜像，以及固定版本的 Compose
配置、环境变量模板、完整性校验清单和初始化脚本。安装过程不访问外网。

## 安装

1. 将整个目录复制到安装服务器。
2. 执行 `./install-offline.sh`。首次执行会校验文件、加载镜像并生成权限为 `600` 的
   `.env`，然后退出。
3. 编辑 `.env`，至少替换 `POSTGRES_PASSWORD` 和 `SECRET_KEY`；按网络拓扑修改
   `API_PUBLIC_URL`、`WEB_PUBLIC_URL`。
4. 再次执行 `./install-offline.sh`。API 容器会先执行 Alembic 升级和幂等初始化，
   脚本在真实健康检查通过后才报告完成。

已有 `.env` 永远不会被脚本覆盖。默认 License 永久有效；如果交付合同有期限，以
ISO 8601 UTC 格式填写 `LICENSE_EXPIRES_AT`，例如 `2027-12-31T23:59:59Z`。

## 运维

```bash
docker compose --env-file .env -f docker-compose.offline.yml ps
docker compose --env-file .env -f docker-compose.offline.yml logs -f api
docker compose --env-file .env -f docker-compose.offline.yml down
```

数据位于命名卷 `yenz-studio-offline_yenz-postgres`、
`yenz-studio-offline_yenz-redis` 和 `yenz-studio-offline_yenz-files`。停止服务不会
删除卷；不要在生产环境执行 `down -v`。备份、恢复、升级与资源规格见源仓库
`docs/deployment.md`。
