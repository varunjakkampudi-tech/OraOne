import { afterEach, describe, expect, it, vi } from "vitest";
import { API_BASE } from "@/lib/api/client";
import {
  changeMemberRole,
  createInvitation,
  listInvitations,
  listMembers,
  removeMember,
  revokeInvitation,
} from "@/lib/api/team";

function stubFetch(body: unknown = {}, status = 200) {
  const calls: { url: string; init: RequestInit }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ url: String(input), init: init ?? {} });
      return new Response(JSON.stringify(body), {
        status,
        headers: { "Content-Type": "application/json" },
      });
    }),
  );
  return calls;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("team API", () => {
  it("lists members and invitations for the organization", async () => {
    const calls = stubFetch({ items: [], total: 0 });
    await listMembers();
    await listInvitations();
    expect(calls.map((c) => c.url)).toEqual([
      `${API_BASE}/team/members?limit=100&offset=0`,
      `${API_BASE}/team/invitations?limit=100&offset=0`,
    ]);
  });

  it("pages through all members when total exceeds one page", async () => {
    const calls: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        calls.push(url);
        const offset = Number(/offset=(\d+)/.exec(url)?.[1] ?? 0);
        const items =
          offset === 0
            ? Array.from({ length: 100 }, (_, i) => ({ id: `m-${i}` }))
            : [{ id: "m-100" }];
        return new Response(JSON.stringify({ items, total: 101, limit: 100, offset }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }),
    );
    const result = await listMembers();
    expect(result.items).toHaveLength(101);
    expect(result.total).toBe(101);
    expect(calls).toEqual([
      `${API_BASE}/team/members?limit=100&offset=0`,
      `${API_BASE}/team/members?limit=100&offset=100`,
    ]);
  });

  it("fetches a single explicit page without paging further", async () => {
    const calls = stubFetch({ items: [], total: 500, limit: 10, offset: 20 });
    await listMembers({ limit: 10, offset: 20 });
    expect(calls.map((c) => c.url)).toEqual([`${API_BASE}/team/members?limit=10&offset=20`]);
  });

  it("changes a member role with PATCH", async () => {
    const calls = stubFetch({ id: "m-1", role: "admin" });
    await changeMemberRole("m-1", "admin");
    expect(calls[0]?.url).toBe(`${API_BASE}/team/members/m-1`);
    expect(calls[0]?.init.method).toBe("PATCH");
    expect(calls[0]?.init.body).toBe(JSON.stringify({ role: "admin" }));
  });

  it("removes a member with DELETE", async () => {
    const calls = stubFetch({ ok: true });
    await removeMember("m-1");
    expect(calls[0]?.url).toBe(`${API_BASE}/team/members/m-1`);
    expect(calls[0]?.init.method).toBe("DELETE");
  });

  it("creates an invitation with an email and role", async () => {
    const calls = stubFetch({ invitation: {}, message: "sent" }, 201);
    await createInvitation({ email: "pat@example.com", role: "viewer" });
    expect(calls[0]?.url).toBe(`${API_BASE}/team/invitations`);
    expect(calls[0]?.init.body).toBe(JSON.stringify({ email: "pat@example.com", role: "viewer" }));
  });

  it("revokes an invitation with DELETE", async () => {
    const calls = stubFetch({ ok: true });
    await revokeInvitation("inv-1");
    expect(calls[0]?.url).toBe(`${API_BASE}/team/invitations/inv-1`);
    expect(calls[0]?.init.method).toBe("DELETE");
  });
});
