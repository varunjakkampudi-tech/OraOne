import { apiRequest } from "./client";

// Public contact / demo / support form. The backend stores the submission and
// notifies the support inbox when a mail provider is configured; the stored
// submission is the record either way, so a success response means received.

export type ContactSubmission = {
  name: string;
  email: string;
  company?: string;
  message: string;
  type: "contact" | "demo";
  turnstile_token?: string;
};

export function submitContact(input: ContactSubmission) {
  return apiRequest<{ message: string; id?: string }>("/contact", {
    method: "POST",
    body: input,
  });
}
