import { QuizRunner } from "@/features/quiz";

export default async function QuizPage({
  params,
  searchParams,
}: {
  params: Promise<{ locale: string; id: string }>;
  searchParams: Promise<{ quiz?: string | string[] }>;
}) {
  const { id } = await params;

  const { quiz } = await searchParams;
  const initialQuizKey = typeof quiz === "string" ? quiz : undefined;
  return (
    <QuizRunner
      key={JSON.stringify([id, initialQuizKey])}
      partId={id}
      initialQuizKey={initialQuizKey}
    />
  );
}
