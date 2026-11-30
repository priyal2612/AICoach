// Server state for an interview: the session (polled while the server is working on it) and its report.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { interviewApi, type Session } from "../api/interview-api";

export const interviewKeys = {
  list: ["interview", "sessions"] as const,
  session: (id: string) => ["interview", "session", id] as const,
  report: (id: string) => ["interview", "report", id] as const,
};

const WORKING = new Set(["evaluating", "completing", "report_generating", "active"]);

export function useSession(id: string) {
  return useQuery({
    queryKey: interviewKeys.session(id),
    queryFn: () => interviewApi.get(id),
    refetchInterval: (q) => (q.state.data && WORKING.has(q.state.data.status) ? 1500 : false),
  });
}

export function useSetSession(id: string) {
  const qc = useQueryClient();
  return (s: Session) => qc.setQueryData(interviewKeys.session(id), s);
}

export function useReport(id: string, enabled: boolean) {
  return useQuery({
    queryKey: interviewKeys.report(id),
    queryFn: () => interviewApi.report(id),
    enabled,
    refetchInterval: (q) => (q.state.data?.status === "pending" || !q.state.data ? 2000 : false),
  });
}

export function useSessions() {
  return useQuery({ queryKey: interviewKeys.list, queryFn: interviewApi.list });
}
