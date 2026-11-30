// Server state for the Coach (TanStack Query). Keys are namespaced by feature.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { coachApi } from "../api/coach-api";

export const coachKeys = {
  conversations: ["coach", "conversations"] as const,
  conversation: (id: string) => ["coach", "conversation", id] as const,
  roadmaps: ["coach", "roadmaps"] as const,
};

export function useConversations() {
  return useQuery({ queryKey: coachKeys.conversations, queryFn: coachApi.conversations });
}

export function useConversation(id: string | null) {
  return useQuery({ queryKey: coachKeys.conversation(id ?? ""), queryFn: () => coachApi.conversation(id!), enabled: !!id });
}

export function useSendMessage() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { id: string; text: string }) => coachApi.send(v.id, v.text),
    onSettled: (_r, _e, v) => {
      qc.invalidateQueries({ queryKey: coachKeys.conversation(v.id) });
      qc.invalidateQueries({ queryKey: coachKeys.conversations });
    },
  });
}

export function useDecideLaunch(id: string | null) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { launchId: string; accept: boolean; consents: string[] }) => coachApi.decide(id!, v.launchId, v.accept, v.consents),
    onSettled: () => qc.invalidateQueries({ queryKey: coachKeys.conversation(id ?? "") }),
  });
}

export function useRoadmaps() {
  return useQuery({ queryKey: coachKeys.roadmaps, queryFn: coachApi.roadmaps });
}
