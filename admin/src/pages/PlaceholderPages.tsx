import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import {
  listAdminComplaints,
  listCodDiscrepancies,
  listGlobalSuggestions,
  listOrderEscalations,
  listPendingFailedHandovers,
  listVerificationQueue,
} from "../lib/adminApi";

type QueueKey =
  | "verifications"
  | "suggestions"
  | "escalations"
  | "complaints"
  | "codDiscrepancies"
  | "failedHandovers";

interface QueueCardConfig {
  key: QueueKey;
  title: string;
  to: string;
  description: string;
}

const QUEUE_CARDS: QueueCardConfig[] = [
  {
    key: "verifications",
    title: "Pending Seller Verifications",
    to: "/verifications",
    description: "Review new vegetable shop applications and approve or reject their documents.",
  },
  {
    key: "suggestions",
    title: "Pending Global Product Suggestions",
    to: "/global-library",
    description: "Check new vegetable items suggested by sellers before adding them to the shared catalog.",
  },
  {
    key: "escalations",
    title: "Prep-Cancel Escalations",
    to: "/escalations",
    description: "Step in when a customer asks to cancel a preparing order and the seller disagrees.",
  },
  {
    key: "complaints",
    title: "Open Customer Complaints",
    to: "/complaints",
    description: "Investigate customer reports about produce quality or delivery issues.",
  },
  {
    key: "codDiscrepancies",
    title: "COD Cash Discrepancies",
    to: "/cod-discrepancies",
    description: "Resolve mismatches between the cash amount reported by the customer and the seller.",
  },
  {
    key: "failedHandovers",
    title: "Pending Failed Handovers",
    to: "/failed-handovers",
    description: "Verify deliveries that could not be completed at the doorstep or dismiss the report.",
  },
];

type QueueCounts = Record<QueueKey, number | null>;

const EMPTY_COUNTS: QueueCounts = {
  verifications: null,
  suggestions: null,
  escalations: null,
  complaints: null,
  codDiscrepancies: null,
  failedHandovers: null,
};

export function DashboardOverviewPage() {
  const { me, session, isSuperAdmin } = useAuth();
  const token = session?.access_token ?? "";
  const [counts, setCounts] = useState<QueueCounts>(EMPTY_COUNTS);

  useEffect(() => {
    if (!token) {
      setCounts(EMPTY_COUNTS);
      return;
    }

    let mounted = true;
    const controller = new AbortController();
    const opts = { signal: controller.signal };

    void Promise.allSettled([
      listVerificationQueue(token, { limit: 1 }, opts),
      listGlobalSuggestions(token, { status: "PENDING", limit: 1 }, opts),
      listOrderEscalations(token, { limit: 1 }, opts),
      listAdminComplaints(token, { status: "OPEN", limit: 1 }, opts),
      listCodDiscrepancies(token, { status: "DISCREPANCY_REPORTED", limit: 1 }, opts),
      listPendingFailedHandovers(token, { limit: 1 }, opts),
    ]).then((results) => {
      if (!mounted) return;
      const readTotal = (index: number): number | null => {
        const res = results[index];
        if (res && res.status === "fulfilled" && typeof res.value?.total === "number") {
          return res.value.total;
        }
        return null;
      };
      setCounts({
        verifications: readTotal(0),
        suggestions: readTotal(1),
        escalations: readTotal(2),
        complaints: readTotal(3),
        codDiscrepancies: readTotal(4),
        failedHandovers: readTotal(5),
      });
    });

    return () => {
      mounted = false;
      controller.abort();
    };
  }, [token]);

  return (
    <section>
      <div className="page-header">
        <h1 className="page-title">Admin Dashboard</h1>
        <p className="page-description">
          Welcome back, {me?.full_name?.trim() || me?.email || "Admin"}. Pick a queue below to
          review pending shop applications, catalog suggestions, and customer order issues.
        </p>
      </div>

      <div className="card">
        <p style={{ margin: 0, color: "var(--sw-text-muted)", lineHeight: 1.55 }}>
          {isSuperAdmin
            ? "You are signed in with full Super Admin access. In addition to daily seller, catalog, and dispute queues, you can manage admin team accounts, platform rules, cities and categories, and view the full audit history."
            : "You are signed in with Operational Admin access. You can review seller applications, approve shared catalog suggestions, moderate listings and reviews, and resolve order disputes. App-wide settings and admin accounts are managed separately."}
        </p>
      </div>

      <div className="card-grid" aria-label="Pending admin queues">
        {QUEUE_CARDS.map((card) => {
          const count = counts[card.key];
          return (
            <Link
              key={card.key}
              to={card.to}
              className="card dashboard-card"
              data-testid={`dashboard-card-${card.key}`}
            >
              <div className="stat-label">{card.title}</div>
              <div className="dashboard-card-count" data-testid={`dashboard-count-${card.key}`}>
                {count === null ? "—" : count}
              </div>
              <p className="dashboard-card-desc">{card.description}</p>
            </Link>
          );
        })}
      </div>
    </section>
  );
}
