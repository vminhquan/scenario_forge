import { redirect } from "next/navigation";

// Test case không còn phiên bản; link cũ dẫn thẳng tới test case.
export default async function VersionDetailPage({ params }: { params: Promise<{ projectId: string; id: string }> }) {
  const { projectId, id } = await params;
  redirect(`/projects/${projectId}/test-cases/${id}`);
}
