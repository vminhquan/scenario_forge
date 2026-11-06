import { ForgotPasswordScreen } from "@/features/console/auth-screen";

export default async function ForgotPasswordPage({ searchParams }: { searchParams: Promise<{ email?: string }> }) {
  return <ForgotPasswordScreen initialEmail={(await searchParams).email ?? ""} />;
}
