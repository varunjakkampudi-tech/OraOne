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

export type NewsletterSubscription = {
  status: string;
  message: string;
};

/**
 * Pricing-launch updates list, reusing the backend newsletter double
 * opt-in (POST /api/newsletter). A success response only means a
 * confirmation email is on its way — the address is not subscribed
 * until the confirmation link is opened, so callers must say that.
 */
export function subscribeNewsletter(input: { email: string; turnstile_token?: string }) {
  return apiRequest<NewsletterSubscription>("/newsletter", {
    method: "POST",
    body: input,
  });
}
