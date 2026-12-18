import { ChatPage } from "@/components/chat/chat-page";

interface HomeProps {
  searchParams: Promise<{ c?: string | string[] }>;
}

export default async function Home({ searchParams }: HomeProps) {
  const { c } = await searchParams;
  return <ChatPage conversationId={typeof c === "string" ? c : null} />;
}
