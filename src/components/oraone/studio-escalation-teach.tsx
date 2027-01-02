import { useState } from "react";
import { Button } from "@/components/ui/button";
import { messageOf } from "@/lib/api/client";
import {
  getEscalationTeachContext,
  teachEscalation,
  type Escalation,
  type TeachContext,
} from "@/lib/api/escalations";

/**
 * Teach-from-escalation: turn this unanswered question plus the team's
 * answer into a knowledge document, so the assistant can answer it
 * next time. The answer is prefilled from the team's latest human
 * reply when there is one; internal notes are never prefilled.
 */
export function EscalationTeach({
  projectId,
  item,
  onTaught,
}: {
  projectId: string;
  item: Escalation;
  onTaught: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [context, setContext] = useState<TeachContext | null>(null);
  const [answer, setAnswer] = useState("");
  const [knowledgeBaseId, setKnowledgeBaseId] = useState("");
  const [resolve, setResolve] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState("");

  // The parent keys this component by escalation id, so a different
  // item always starts with a fresh form; drafts never carry over.
  async function openForm() {
    setOpen(true);
    setError("");
    if (context) return;
    try {
      const loaded = await getEscalationTeachContext(projectId, item.id);
      setContext(loaded);
      setAnswer((previous) => previous || loaded.suggested_answer || "");
    } catch (err) {
      setError(messageOf(err, "Couldn't load the teach form."));
    }
  }

  async function teach() {
    if (!answer.trim()) return;
    setBusy(true);
    setError("");
    try {
      const result = await teachEscalation(projectId, item.id, {
        answer: answer.trim(),
        knowledgeBaseId: knowledgeBaseId || null,
        resolve,
      });
      setDone(
        result.created
          ? `Taught. Added to “${result.knowledge_base_name}” and being prepared for answers.`
          : `Already taught. This answer is in “${result.knowledge_base_name}”.`,
      );
      setOpen(false);
      onTaught();
    } catch (err) {
      setError(messageOf(err, "Couldn't teach this answer. Nothing was added."));
    } finally {
      setBusy(false);
    }
  }

  if (item.taught_document_id && !done) {
    return (
      <div className="grid gap-1 text-sm">
        <h3 className="font-medium">Taught to your assistant</h3>
        <p className="text-muted-foreground">
          This question and answer are in your knowledge
          {item.taught_at ? ` since ${new Date(item.taught_at).toLocaleString()}` : ""}. Edit the
          taught document in Knowledge to change the answer.
        </p>
      </div>
    );
  }

  return (
    <div className="grid gap-2">
      <h3 className="font-medium">Teach your assistant</h3>
      <p className="text-xs text-muted-foreground">
        Add the answer to your knowledge so the assistant can answer this question next time.
      </p>
      {done && (
        <p role="status" className="text-sm">
          {done}
        </p>
      )}
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      )}
      {!open ? (
        <Button variant="outline" onClick={openForm}>
          Teach this answer
        </Button>
      ) : (
        <div className="grid gap-3">
          <label className="grid gap-1 text-sm" htmlFor="escalation-teach-answer">
            Answer the assistant should give
            <textarea
              id="escalation-teach-answer"
              className="min-h-24 rounded-lg border border-border bg-background p-2"
              value={answer}
              maxLength={4000}
              placeholder="Write the answer in your own words."
              onChange={(event) => setAnswer(event.target.value)}
            />
          </label>
          {context?.suggested_answer && (
            <p className="text-xs text-muted-foreground">
              Prefilled from your latest reply to this visitor. Check it before teaching.
            </p>
          )}
          <label className="grid gap-1 text-sm" htmlFor="escalation-teach-kb">
            Knowledge base
            <select
              id="escalation-teach-kb"
              className="rounded-lg border border-border bg-background p-2"
              value={knowledgeBaseId}
              onChange={(event) => setKnowledgeBaseId(event.target.value)}
            >
              <option value="">Automatic (best match for this workspace)</option>
              {(context?.knowledge_bases ?? []).map((kb) => (
                <option key={kb.id} value={kb.id}>
                  {kb.name}
                  {kb.project_scoped ? "" : " (all workspaces)"}
                </option>
              ))}
            </select>
          </label>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={resolve}
              onChange={(event) => setResolve(event.target.checked)}
            />
            Also mark this item resolved
          </label>
          <div className="flex flex-wrap gap-2">
            <Button disabled={busy || !answer.trim()} onClick={teach}>
              {busy ? "Teaching…" : "Teach"}
            </Button>
            <Button variant="outline" disabled={busy} onClick={() => setOpen(false)}>
              Cancel
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
