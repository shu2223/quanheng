// The calls to the local service: what they send, and what they make of what comes back.
import { api, ApiFailure, failureText } from "./client";

function answer(status: number, body: string | null, type = "application/json"): Response {
  return new Response(body, { status, headers: body === null ? {} : { "Content-Type": type } });
}

let fetched: ReturnType<typeof vi.fn>;

beforeEach(() => {
  document.head.innerHTML = '<meta name="quanheng-token" content="t0ken">';
  fetched = vi.fn();
  vi.stubGlobal("fetch", fetched);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

function sent(): { url: string; init: RequestInit; headers: Record<string, string> } {
  const [url, init] = fetched.mock.calls[0] as [string, RequestInit];
  return { url, init, headers: init.headers as Record<string, string> };
}

test("every call carries the token; JSON goes as JSON, a file as its own bytes", async () => {
  fetched.mockResolvedValueOnce(answer(200, "[]"));
  await api.list();
  expect(sent().headers["X-Quanheng-Token"]).toBe("t0ken");
  expect(sent().headers["Content-Type"]).toBeUndefined(); // a GET has no body

  fetched.mockReset();
  fetched.mockResolvedValueOnce(answer(201, '{"id":"abcdef123456"}'));
  await api.create({ title: "x" });
  expect(sent().init.method).toBe("POST");
  expect(sent().headers["Content-Type"]).toBe("application/json");
  expect(JSON.parse(sent().init.body as string)).toEqual({ model: { title: "x" } });

  fetched.mockReset();
  fetched.mockResolvedValueOnce(answer(200, '{"ok":true}'));
  const bytes = new Uint8Array([0xef, 0xbb, 0xbf, 0x7b, 0x7d]);
  await api.checkProblem(bytes);
  expect(sent().headers["Content-Type"]).toBe("application/octet-stream");
  expect(sent().init.body).toBe(bytes); // not decoded, not re-encoded: the BOM stays
});

test("an id is put into the path escaped", async () => {
  fetched.mockResolvedValueOnce(answer(204, null));
  await api.remove("a/../b");
  expect(sent().url).toBe("/api/decisions/a%2F..%2Fb");
});

test("a refusal carries the service's reason", async () => {
  fetched.mockResolvedValueOnce(answer(409, '{"code":"unconfirmed","message":"还有没确认的","targets":["criteria.a.bad"]}'));
  const failure = await api.get("abcdef123456").catch((e: unknown) => e);
  expect(failure).toBeInstanceOf(ApiFailure);
  expect((failure as ApiFailure).status).toBe(409);
  expect((failure as ApiFailure).error.code).toBe("unconfirmed");
  expect(failureText(failure)).toBe("还有没确认的");
});

test("an answer that is not the service's says so, and does not claim the service is gone", async () => {
  for (const [status, body, type] of [
    [404, "<html>Not Found</html>", "text/html"],
    [500, "Internal Server Error", "text/plain"],
    [200, "<html>a page, not JSON</html>", "text/html"],
    [502, '{"detail":"no message field"}', "application/json"],
  ] as const) {
    fetched.mockReset();
    fetched.mockResolvedValueOnce(answer(status, body, type));
    const failure = await api.list().catch((e: unknown) => e);
    expect(failure).toBeInstanceOf(ApiFailure);
    expect((failure as ApiFailure).error.code).toBe("bad_answer");
    expect(failureText(failure)).toContain(`HTTP ${status}`);
    expect(failureText(failure)).not.toContain("连不上");
  }
});

test("a service that cannot be reached is said to be unreachable", async () => {
  fetched.mockRejectedValueOnce(new TypeError("Failed to fetch"));
  const failure = await api.list().catch((e: unknown) => e);
  expect(failure).not.toBeInstanceOf(ApiFailure);
  expect(failureText(failure)).toContain("连不上本地服务");
});
