import { describe, expect, it, vi } from "vitest";

import { ApiError, bearerAuth, createApi, login, tmaAuth, type FetchLike } from "./api";

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

describe("createApi", () => {
  it("sends every call of another language pair under its base", async () => {
    const fetchImpl = vi.fn<FetchLike>().mockImplementation(async () => jsonResponse(200, { token: "t" }));
    const api = createApi(bearerAuth("tok"), fetchImpl, "/de/api");

    await api.me();
    await api.audio(3);
    await login("123456", fetchImpl, "/de/api");

    expect(fetchImpl.mock.calls.map(([url]) => url)).toEqual([
      "/de/api/me",
      "/de/api/reviews/3/audio",
      "/de/api/auth/login",
    ]);
  });

  it("sends the tma Authorization header", async () => {
    const fetchImpl = vi.fn<FetchLike>().mockResolvedValue(jsonResponse(200, { telegram_id: 1 }));
    const api = createApi(tmaAuth("query_id=1&hash=abc"), fetchImpl);

    await api.me();

    const [url, init] = fetchImpl.mock.calls[0]!;
    expect(url).toBe("/api/me");
    expect(new Headers(init?.headers).get("Authorization")).toBe("tma query_id=1&hash=abc");
  });

  it("builds the queue URL with limit and first", async () => {
    const fetchImpl = vi.fn<FetchLike>().mockImplementation(async () => jsonResponse(200, { cards: [], total_due: 0 }));
    const api = createApi(tmaAuth("x"), fetchImpl);

    await api.queue(20, 42);
    await api.queue();

    expect(fetchImpl.mock.calls[0]![0]).toBe("/api/reviews/queue?limit=20&first=42");
    expect(fetchImpl.mock.calls[1]![0]).toBe("/api/reviews/queue?limit=50");
  });

  it("subscribes, unsubscribes and tests notifications", async () => {
    const fetchImpl = vi
      .fn<FetchLike>()
      .mockResolvedValueOnce(new Response(null, { status: 204 }))
      .mockResolvedValueOnce(new Response(null, { status: 204 }))
      .mockResolvedValueOnce(jsonResponse(200, { delivered: 1 }));
    const api = createApi(bearerAuth("tok"), fetchImpl);
    const subscription = { endpoint: "https://fcm.googleapis.com/x", keys: { p256dh: "p", auth: "a" } };

    await api.subscribePush(subscription);
    await api.unsubscribePush("https://fcm.googleapis.com/x");
    expect(await api.testPush()).toEqual({ delivered: 1 });

    const calls = fetchImpl.mock.calls.map(([url, init]) => [url, init?.method, init?.body]);
    expect(calls).toEqual([
      ["/api/push/subscription", "PUT", JSON.stringify(subscription)],
      ["/api/push/subscription", "DELETE", JSON.stringify({ endpoint: "https://fcm.googleapis.com/x" })],
      ["/api/push/test", "POST", undefined],
    ]);
  });

  it("posts a JSON grade body", async () => {
    const fetchImpl = vi.fn<FetchLike>().mockResolvedValue(jsonResponse(200, { card_id: 7 }));
    const api = createApi(tmaAuth("x"), fetchImpl);

    await api.grade(7, 3);

    const [url, init] = fetchImpl.mock.calls[0]!;
    expect(url).toBe("/api/reviews/7/grade");
    expect(init?.method).toBe("POST");
    expect(init?.body).toBe('{"quality":3}');
    expect(new Headers(init?.headers).get("Content-Type")).toBe("application/json");
  });

  it("posts text to translate and saves a chosen option", async () => {
    const fetchImpl = vi.fn<FetchLike>().mockImplementation(async () => jsonResponse(200, { id: "a b" }));
    const api = createApi(bearerAuth("tok"), fetchImpl);

    await api.translate("dom");
    await api.saveTranslation("a b", 1);

    const [url, init] = fetchImpl.mock.calls[0]!;
    expect(url).toBe("/api/translations");
    expect(init?.method).toBe("POST");
    expect(init?.body).toBe('{"text":"dom"}');
    const [saveUrl, saveInit] = fetchImpl.mock.calls[1]!;
    expect(saveUrl).toBe("/api/translations/a%20b/save");
    expect(saveInit?.body).toBe('{"option_index":1}');
    expect(new Headers(saveInit?.headers).get("Authorization")).toBe("Bearer tok");
  });

  it("uploads a word list file as is, as text/csv", async () => {
    const fetchImpl = vi.fn<FetchLike>().mockImplementation(async () => jsonResponse(200, { added: 1 }));
    const api = createApi(bearerAuth("tok"), fetchImpl);
    const file = new Blob(['"dom","дом"\n'], { type: "text/csv" });

    const result = await api.importCsv(file);

    expect(result.added).toBe(1);
    const [url, init] = fetchImpl.mock.calls[0]!;
    expect(url).toBe("/api/cards/import");
    expect(init?.method).toBe("POST");
    expect(init?.body).toBe(file);
    const headers = new Headers(init?.headers);
    expect(headers.get("Content-Type")).toBe("text/csv");
    expect(headers.get("Authorization")).toBe("Bearer tok");
  });

  it("browses the wordbank, adds a topic and updates settings", async () => {
    const fetchImpl = vi.fn<FetchLike>().mockImplementation(async () => jsonResponse(200, {}));
    const api = createApi(bearerAuth("tok"), fetchImpl);

    await api.wordbank();
    await api.wordbankTopic(10001);
    await api.addWordbankTopic(10001);
    await api.addWordbankTopic(10001, ["dom", "kot"]);
    await api.settings();
    await api.updateSettings({ reminders_per_day: 3 });

    const calls = fetchImpl.mock.calls.map(([url, init]) => [url, init?.method ?? "GET", init?.body]);
    expect(calls).toEqual([
      ["/api/wordbank", "GET", undefined],
      ["/api/wordbank/topics/10001", "GET", undefined],
      ["/api/wordbank/topics/10001", "POST", undefined],
      ["/api/wordbank/topics/10001", "POST", '{"words":["dom","kot"]}'],
      ["/api/settings", "GET", undefined],
      ["/api/settings", "PUT", '{"reminders_per_day":3}'],
    ]);
  });

  it("lists, opens, starts and answers grammar tests", async () => {
    const fetchImpl = vi.fn<FetchLike>().mockImplementation(async () => jsonResponse(200, {}));
    const api = createApi(tmaAuth("x"), fetchImpl);

    await api.exercises();
    await api.exercise("biernik 1.2");
    await api.startExercise("biernik-1.2");
    await api.answerExercise(7, 0, "Mecz");

    const calls = fetchImpl.mock.calls.map(([url, init]) => [url, init?.method ?? "GET", init?.body]);
    expect(calls).toEqual([
      ["/api/exercises", "GET", undefined],
      ["/api/exercises/biernik%201.2", "GET", undefined],
      ["/api/exercises/biernik-1.2/runs", "POST", undefined],
      ["/api/exercises/runs/7/answers", "POST", '{"gap_index":0,"answer":"Mecz"}'],
    ]);
  });

  it("sends Hard as quality 2", async () => {
    const fetchImpl = vi.fn<FetchLike>().mockResolvedValue(jsonResponse(200, { card_id: 7 }));
    const api = createApi(tmaAuth("x"), fetchImpl);

    await api.grade(7, 2);

    expect(fetchImpl.mock.calls[0]![1]?.body).toBe('{"quality":2}');
  });

  it("marks and unmarks a card as known", async () => {
    const fetchImpl = vi.fn<FetchLike>().mockImplementation(async () => jsonResponse(200, { card_id: 7, known: true }));
    const api = createApi(tmaAuth("x"), fetchImpl);

    await api.markKnown(7);
    await api.unmarkKnown(7);

    expect(fetchImpl.mock.calls.map(([url, init]) => [url, init?.method])).toEqual([
      ["/api/reviews/7/known", "POST"],
      ["/api/reviews/7/known", "DELETE"],
    ]);
  });

  it("fetches audio with the auth header", async () => {
    const fetchImpl = vi.fn<FetchLike>().mockResolvedValue(new Response(new Blob(["mp3"]), { status: 200 }));
    const api = createApi(tmaAuth("x"), fetchImpl);

    const blob = await api.audio(7);

    const [url, init] = fetchImpl.mock.calls[0]!;
    expect(url).toBe("/api/reviews/7/audio");
    expect(new Headers(init?.headers).get("Authorization")).toBe("tma x");
    expect(await blob.text()).toBe("mp3");
  });

  it("maps the error envelope to ApiError", async () => {
    const fetchImpl = vi
      .fn<FetchLike>()
      .mockImplementation(async () => jsonResponse(403, { error: "access_disabled", message: "nope" }));
    const api = createApi(tmaAuth("x"), fetchImpl);

    await expect(api.me()).rejects.toMatchObject({ status: 403, code: "access_disabled", message: "nope" });
    await expect(api.me()).rejects.toBeInstanceOf(ApiError);
  });

  it("falls back to http_<status> for non-JSON errors", async () => {
    const fetchImpl = vi.fn<FetchLike>().mockResolvedValue(new Response("<html>502</html>", { status: 502 }));
    const api = createApi(tmaAuth("x"), fetchImpl);

    await expect(api.me()).rejects.toMatchObject({ status: 502, code: "http_502" });
  });

  it("retries exactly once on a network failure", async () => {
    const fetchImpl = vi
      .fn<FetchLike>()
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValueOnce(jsonResponse(200, { telegram_id: 1 }));
    const api = createApi(tmaAuth("x"), fetchImpl);

    await expect(api.me()).resolves.toEqual({ telegram_id: 1 });
    expect(fetchImpl).toHaveBeenCalledTimes(2);
  });

  it("does not retry after a received response", async () => {
    const fetchImpl = vi.fn<FetchLike>().mockResolvedValue(jsonResponse(500, { error: "boom", message: "x" }));
    const api = createApi(tmaAuth("x"), fetchImpl);

    await expect(api.grade(1, 5)).rejects.toBeInstanceOf(ApiError);
    expect(fetchImpl).toHaveBeenCalledTimes(1);
  });

  it("sends a bearer token from the installed app", async () => {
    const fetchImpl = vi.fn<FetchLike>().mockResolvedValue(jsonResponse(200, { telegram_id: 1 }));

    await createApi(bearerAuth("tok"), fetchImpl).me();

    expect(new Headers(fetchImpl.mock.calls[0]![1]?.headers).get("Authorization")).toBe("Bearer tok");
  });

  it("logs in with a code and no Authorization header", async () => {
    const fetchImpl = vi.fn<FetchLike>().mockResolvedValue(jsonResponse(200, { token: "tok" }));

    await expect(login("123456", fetchImpl)).resolves.toBe("tok");

    const [url, init] = fetchImpl.mock.calls[0]!;
    expect(url).toBe("/api/auth/login");
    expect(init?.method).toBe("POST");
    expect(init?.body).toBe('{"code":"123456"}');
    expect(new Headers(init?.headers).has("Authorization")).toBe(false);
  });

  it("maps a wrong login code to ApiError", async () => {
    const fetchImpl = vi.fn<FetchLike>().mockResolvedValue(jsonResponse(401, { error: "invalid_code", message: "x" }));

    await expect(login("000000", fetchImpl)).rejects.toMatchObject({ status: 401, code: "invalid_code" });
  });

  it("logs out with the bearer token", async () => {
    const fetchImpl = vi.fn<FetchLike>().mockResolvedValue(new Response(null, { status: 204 }));

    await createApi(bearerAuth("tok"), fetchImpl).logout();

    const [url, init] = fetchImpl.mock.calls[0]!;
    expect(url).toBe("/api/auth/logout");
    expect(init?.method).toBe("POST");
    expect(new Headers(init?.headers).get("Authorization")).toBe("Bearer tok");
  });
});
