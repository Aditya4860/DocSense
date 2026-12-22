import { ChatPage } from "@/components/chat/chat-page";

interface HomeProps {
  searchParams: Promise<{ c?: string | string[]; doc?: string | string[] }>;
}

export default async function Home({ searchParams }: HomeProps) {
  const { c, doc } = await searchParams;
  return (
    <ChatPage
      conversationId={typeof c === "string" ? c : null}
      documentId={typeof doc === "string" ? doc : null}
    />
  );
}
