export type AdminRole = "operational_admin" | "super_admin";

export interface AuthMeResponse {
  user_id: string;
  full_name: string | null;
  email: string | null;
  contact_phone: string | null;
  preferred_language: string;
  roles: string[];
  seller_status: string;
  seller_id: string | null;
  is_restricted: boolean;
  restriction_until: string | null;
  is_banned: boolean;
}

export interface ApiErrorBody {
  code: string;
  message: string;
  details?: unknown;
  request_id?: string | null;
}

export interface ApiErrorEnvelope {
  error: ApiErrorBody;
}
