import { redirect } from "next/navigation";

// Danh sách test case nằm ở Test Suite; /projects/{id}/test-cases/{caseId} là trang chi tiết.
export default async function TestCasesPage({ params }: { params: Promise<{ projectId: string }> }) {
  redirect(`/projects/${(await params).projectId}/test-suite`);
}
