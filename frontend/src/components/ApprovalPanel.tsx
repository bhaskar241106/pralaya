import { useState } from "react";
import { CheckCircle2, ShieldAlert, XCircle } from "lucide-react";
import type { Approval, ApprovalDecision } from "../types/contracts";

interface ApprovalPanelProps {
  approvals: Approval[];
  canApprove: boolean;
  onDecide: (approvalId: string, decision: ApprovalDecision, reason: string) => Promise<void>;
}

export function ApprovalPanel({ approvals, canApprove, onDecide }: ApprovalPanelProps) {
  const [reasons, setReasons] = useState<Record<string, string>>({});
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleAction(approvalId: string, decision: ApprovalDecision) {
    const reason = (reasons[approvalId] || "").trim() || `Official ${decision} after operational review.`;
    setError(null);
    setBusyId(approvalId);
    try {
      await onDecide(approvalId, decision, reason);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to record decision");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <section className="panel">
      <header className="panel-header">
        <h2 className="panel-title">
          <ShieldAlert size={16} /> Human-in-the-Loop Approval Gate
        </h2>
        <span className="badge badge-amber">{approvals.length} actions</span>
      </header>
      <div className="panel-body">
        {error && <div className="alert-banner alert-error">{error}</div>}
        {approvals.length === 0 ? (
          <p className="muted">Select or submit an incident to inspect proposed actions.</p>
        ) : (
          <div className="card-list">
            {approvals.map((item) => (
              <div key={item.approval_id} className="data-card">
                <div className="row-between">
                  <span className="badge badge-navy">{item.action_type}</span>
                  <span
                    className={`badge ${
                      item.decision === "approved"
                        ? "badge-green"
                        : item.decision === "rejected"
                        ? "badge-crimson"
                        : "badge-amber"
                    }`}
                  >
                    {item.decision}
                  </span>
                </div>
                <p style={{ margin: "0.45rem 0", fontSize: "0.84rem" }}>{item.action_summary}</p>
                <div className="muted">
                  Requested by: {item.requested_by}
                  {item.reviewed_by ? ` | Reviewed by: ${item.reviewed_by}` : ""}
                </div>
                {item.decision_reason && (
                  <div className="muted" style={{ marginTop: "0.25rem" }}>
                    Reason: {item.decision_reason}
                  </div>
                )}

                {item.decision === "pending" && canApprove && (
                  <div style={{ marginTop: "0.6rem", display: "grid", gap: "0.45rem" }}>
                    <input
                      className="input"
                      placeholder="Enter verification / decision note..."
                      value={reasons[item.approval_id] || ""}
                      onChange={(e) =>
                        setReasons((prev) => ({ ...prev, [item.approval_id]: e.target.value }))
                      }
                    />
                    <div className="row-between">
                      <button
                        type="button"
                        className="btn btn-approve"
                        disabled={busyId === item.approval_id}
                        onClick={() => handleAction(item.approval_id, "approved")}
                      >
                        <CheckCircle2 size={14} /> Approve
                      </button>
                      <button
                        type="button"
                        className="btn btn-reject"
                        disabled={busyId === item.approval_id}
                        onClick={() => handleAction(item.approval_id, "rejected")}
                      >
                        <XCircle size={14} /> Reject
                      </button>
                    </div>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
