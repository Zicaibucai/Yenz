import { PublishedApplication } from "../../../src/features/published/PublishedApplication";

export default async function PublishedPage({
  params,
}: {
  params: Promise<{ slug: string }>;
}) {
  const { slug } = await params;
  return <PublishedApplication slug={slug} />;
}
