"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  CalendarDays,
  Database,
  FileSearch,
  FileText,
  Hash,
  RefreshCw,
  Search,
  ShieldCheck,
  Trash2,
  Upload,
} from "lucide-react";
import { useState, type FormEvent } from "react";

import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorNotice,
  Field,
  Input,
  LoadingBlock,
  Textarea,
} from "../../components/ui";
import { backend } from "../../lib/api";
import type {
  Application,
  KnowledgeDocument,
  KnowledgeHit,
} from "../../lib/types";

export function KnowledgePage({
  application,
  onBack,
}: {
  application: Application;
  onBack: () => void;
}) {
  const queryClient = useQueryClient();
  const documents = useQuery({
    queryKey: ["knowledge-documents", application.id],
    queryFn: () => backend.knowledgeDocuments(application.id),
  });
  const snapshots = useQuery({
    queryKey: ["knowledge-snapshots", application.id],
    queryFn: () => backend.knowledgeSnapshots(application.id),
  });
  const [file, setFile] = useState<File | null>(null);
  const [tags, setTags] = useState("制度");
  const [sourceDate, setSourceDate] = useState("");
  const [strategy, setStrategy] =
    useState<KnowledgeDocument["split_strategy"]>("PARAGRAPH");
  const [chunkSize, setChunkSize] = useState(800);
  const [overlap, setOverlap] = useState(100);
  const [activeDocumentId, setActiveDocumentId] = useState("");
  const [question, setQuestion] = useState("超过100万元采购需要谁审批？");
  const [filterFilename, setFilterFilename] = useState("");
  const [filterTags, setFilterTags] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [hits, setHits] = useState<KnowledgeHit[] | null>(null);

  const upload = useMutation({
    mutationFn: () => {
      if (!file) throw new Error("请选择知识文档");
      return backend.uploadKnowledgeDocument(application.id, file, {
        tags,
        sourceDate,
        splitStrategy: strategy,
        chunkSize,
        overlap,
      });
    },
    onSuccess: async () => {
      setFile(null);
      await queryClient.invalidateQueries({
        queryKey: ["knowledge-documents", application.id],
      });
    },
  });
  const rechunk = useMutation({
    mutationFn: () => {
      if (!activeDocumentId) throw new Error("请先选择要重新切分的文档");
      return backend.rechunkKnowledgeDocument(
        application.id,
        activeDocumentId,
        {
          split_strategy: strategy,
          chunk_size: chunkSize,
          overlap,
        },
      );
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({
        queryKey: ["knowledge-documents", application.id],
      });
    },
  });
  const remove = useMutation({
    mutationFn: (documentId: string) =>
      backend.deleteKnowledgeDocument(application.id, documentId),
    onSuccess: async () => {
      await queryClient.invalidateQueries({
        queryKey: ["knowledge-documents", application.id],
      });
    },
  });
  const search = useMutation({
    mutationFn: () =>
      backend.searchKnowledge(application.id, {
        question,
        top_k: 5,
        filters: {
          file_names: filterFilename ? [filterFilename] : [],
          tags: splitTags(filterTags),
          date_from: dateFrom || null,
          date_to: dateTo || null,
        },
      }),
    onSuccess: (result) => setHits(result.results),
  });

  function submitUpload(event: FormEvent) {
    event.preventDefault();
    upload.mutate();
  }

  function chooseForRechunk(document: KnowledgeDocument) {
    setActiveDocumentId(document.id);
    setStrategy(document.split_strategy);
    setChunkSize(document.chunk_size);
    setOverlap(document.overlap);
  }

  if (documents.isLoading) {
    return <LoadingBlock label="正在加载应用知识库" />;
  }
  if (documents.error) {
    return (
      <ErrorNotice
        message={documents.error.message}
        onRetry={() => void documents.refetch()}
      />
    );
  }

  return (
    <div className="page knowledge-page" data-testid="knowledge-page">
      <header className="page-heading compact-heading">
        <div className="heading-with-back">
          <Button variant="ghost" size="sm" onClick={onBack}>
            <ArrowLeft size={18} />
          </Button>
          <div>
            <span className="eyebrow">APPLICATION KNOWLEDGE CONTROL</span>
            <h1>知识库管理</h1>
            <p>
              {application.name} · 文档、分块、过滤与冻结快照均绑定当前应用。
            </p>
          </div>
        </div>
        <Badge tone="info">
          <Database size={13} />
          {documents.data?.length ?? 0} 份文档
        </Badge>
      </header>

      <section className="knowledge-layout">
        <div className="knowledge-main-column">
          <Card className="knowledge-documents-card">
            <div className="section-head compact">
              <div>
                <h2>文档与分块</h2>
                <p>支持 PDF、DOCX、TXT、Markdown；索引完全在应用内。</p>
              </div>
              <FileText size={19} />
            </div>
            {documents.data?.length ? (
              <div className="knowledge-document-list">
                {documents.data.map((document) => (
                  <div
                    className={
                      activeDocumentId === document.id
                        ? "knowledge-document-row selected"
                        : "knowledge-document-row"
                    }
                    key={document.id}
                  >
                    <FileText size={17} />
                    <button onClick={() => chooseForRechunk(document)}>
                      <strong>{document.original_name}</strong>
                      <span>
                        {strategyLabel(document.split_strategy)} ·{" "}
                        {document.chunk_count} 个分块
                      </span>
                    </button>
                    <div className="knowledge-tags">
                      {document.tags.map((tag) => (
                        <Badge tone="neutral" key={tag}>
                          {tag}
                        </Badge>
                      ))}
                    </div>
                    <span>{document.source_date || "未标注日期"}</span>
                    <Button
                      variant="ghost"
                      size="sm"
                      aria-label={`删除 ${document.original_name}`}
                      onClick={() => {
                        if (
                          window.confirm(
                            `确认从活知识库移除“${document.original_name}”？已有冻结快照不会受影响。`,
                          )
                        ) {
                          remove.mutate(document.id);
                        }
                      }}
                    >
                      <Trash2 size={14} />
                    </Button>
                  </div>
                ))}
              </div>
            ) : (
              <EmptyState
                icon={<Database size={24} />}
                title="知识库为空"
                description="上传第一份制度或业务文档后即可切分并执行检索测试。"
              />
            )}
            {remove.error ? <ErrorNotice message={remove.error.message} /> : null}
          </Card>

          <Card className="knowledge-search-card">
            <div className="section-head compact">
              <div>
                <h2>检索测试</h2>
                <p>查看实际命中段落、确定性分数和可渲染引用。</p>
              </div>
              <FileSearch size={19} />
            </div>
            <Field label="测试问题">
              <Textarea
                rows={3}
                value={question}
                onChange={(event) => setQuestion(event.target.value)}
              />
            </Field>
            <div className="knowledge-filter-grid">
              <Field label="文件名">
                <select
                  className="input"
                  value={filterFilename}
                  onChange={(event) => setFilterFilename(event.target.value)}
                >
                  <option value="">全部文档</option>
                  {documents.data?.map((document) => (
                    <option key={document.id} value={document.original_name}>
                      {document.original_name}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="标签">
                <Input
                  value={filterTags}
                  onChange={(event) => setFilterTags(event.target.value)}
                  placeholder="采购, 制度"
                />
              </Field>
              <Field label="起始日期">
                <Input
                  type="date"
                  value={dateFrom}
                  onChange={(event) => setDateFrom(event.target.value)}
                />
              </Field>
              <Field label="结束日期">
                <Input
                  type="date"
                  value={dateTo}
                  onChange={(event) => setDateTo(event.target.value)}
                />
              </Field>
            </div>
            {search.error ? <ErrorNotice message={search.error.message} /> : null}
            <Button
              onClick={() => search.mutate()}
              disabled={!question.trim() || search.isPending}
              data-testid="knowledge-search"
            >
              <Search size={15} />
              {search.isPending ? "检索中…" : "测试检索"}
            </Button>
            {hits ? (
              hits.length ? (
                <div className="knowledge-hit-list">
                  {hits.map((hit) => (
                    <article key={hit.chunk_id}>
                      <div>
                        <Badge tone="info">{hit.citation.label}</Badge>
                        <strong>{hit.document_name}</strong>
                        <span>得分 {hit.score.toFixed(4)}</span>
                      </div>
                      <p>{hit.content}</p>
                      <small>
                        {hit.citation.location} ·{" "}
                        {hit.source_date || "未标注日期"} ·{" "}
                        {hit.tags.join(" / ") || "无标签"}
                      </small>
                    </article>
                  ))}
                </div>
              ) : (
                <EmptyState
                  icon={<Search size={22} />}
                  title="没有命中段落"
                  description="可调整问题、文件名、日期或标签过滤条件后重试。"
                />
              )
            ) : (
              <p className="empty-copy">
                输入问题并执行检索后，这里显示命中原文和得分。
              </p>
            )}
          </Card>
        </div>

        <aside className="knowledge-side-column">
          <form onSubmit={submitUpload}>
            <Card className="knowledge-upload-card">
              <div className="section-head compact">
                <div>
                  <h2>上传与切分</h2>
                  <p>同一配置也可写入 KNOWLEDGE_SEARCH 节点。</p>
                </div>
                <Upload size={19} />
              </div>
              <Field label="知识文档">
                <Input
                  type="file"
                  accept=".pdf,.docx,.txt,.md"
                  onChange={(event) =>
                    setFile(event.target.files?.[0] ?? null)
                  }
                />
              </Field>
              <Field label="标签" hint="逗号分隔，供运行时元数据过滤。">
                <Input
                  value={tags}
                  onChange={(event) => setTags(event.target.value)}
                />
              </Field>
              <Field label="文档日期">
                <Input
                  type="date"
                  value={sourceDate}
                  onChange={(event) => setSourceDate(event.target.value)}
                />
              </Field>
              <SplitFields
                strategy={strategy}
                chunkSize={chunkSize}
                overlap={overlap}
                onStrategy={setStrategy}
                onChunkSize={setChunkSize}
                onOverlap={setOverlap}
              />
              {upload.error ? (
                <ErrorNotice message={upload.error.message} />
              ) : null}
              {rechunk.error ? (
                <ErrorNotice message={rechunk.error.message} />
              ) : null}
              <Button type="submit" disabled={!file || upload.isPending}>
                <Upload size={15} />
                {upload.isPending ? "解析并建索引…" : "上传并建立索引"}
              </Button>
              <Button
                variant="secondary"
                onClick={() => rechunk.mutate()}
                disabled={!activeDocumentId || rechunk.isPending}
                data-testid="rechunk-document"
              >
                <RefreshCw size={15} />
                {rechunk.isPending ? "重新切分中…" : "按当前参数重新切分"}
              </Button>
            </Card>
          </form>

          <Card className="knowledge-snapshot-card">
            <div className="section-head compact">
              <div>
                <h2>冻结快照</h2>
                <p>发布时生成，只读保存文档清单与全部分块。</p>
              </div>
              <ShieldCheck size={19} />
            </div>
            {snapshots.isLoading ? (
              <LoadingBlock label="读取快照" />
            ) : snapshots.data?.length ? (
              <div className="snapshot-list">
                {snapshots.data.map((snapshot) => (
                  <div key={snapshot.id}>
                    <Hash size={14} />
                    <div>
                      <strong>{snapshot.sha256.slice(0, 12)}</strong>
                      <span>
                        {snapshot.document_count} 文档 · {snapshot.chunk_count}{" "}
                        分块
                      </span>
                    </div>
                    <small>
                      <CalendarDays size={12} />
                      {new Date(snapshot.created_at).toLocaleString("zh-CN")}
                    </small>
                  </div>
                ))}
              </div>
            ) : (
              <p className="empty-copy">
                尚无快照。在发布页勾选“冻结知识库快照”后生成。
              </p>
            )}
          </Card>
        </aside>
      </section>
    </div>
  );
}

function SplitFields({
  strategy,
  chunkSize,
  overlap,
  onStrategy,
  onChunkSize,
  onOverlap,
}: {
  strategy: KnowledgeDocument["split_strategy"];
  chunkSize: number;
  overlap: number;
  onStrategy: (value: KnowledgeDocument["split_strategy"]) => void;
  onChunkSize: (value: number) => void;
  onOverlap: (value: number) => void;
}) {
  return (
    <>
      <Field label="切分策略">
        <select
          className="input"
          value={strategy}
          onChange={(event) =>
            onStrategy(
              event.target.value as KnowledgeDocument["split_strategy"],
            )
          }
        >
          <option value="PARAGRAPH">按段落</option>
          <option value="FIXED">固定长度 + 重叠</option>
          <option value="MARKDOWN_HEADING">按 Markdown 标题层级</option>
        </select>
      </Field>
      <div className="field-row">
        <Field label="分块长度">
          <Input
            type="number"
            min={100}
            max={4000}
            value={chunkSize}
            onChange={(event) => onChunkSize(Number(event.target.value))}
          />
        </Field>
        <Field label="重叠长度">
          <Input
            type="number"
            min={0}
            max={Math.max(0, chunkSize - 1)}
            value={overlap}
            onChange={(event) => onOverlap(Number(event.target.value))}
          />
        </Field>
      </div>
    </>
  );
}

function splitTags(value: string) {
  return value
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

function strategyLabel(strategy: KnowledgeDocument["split_strategy"]) {
  return {
    PARAGRAPH: "按段落",
    FIXED: "固定长度",
    MARKDOWN_HEADING: "Markdown 标题",
  }[strategy];
}
