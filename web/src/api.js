const headers = (token, extra) => ({
  "Content-Type": "application/json",
  ...(token && { Authorization: `Bearer ${token}` }),
  ...extra,
});

export async function api(path, { token, method = "GET", body, headers: extra } = {}) {
  const response = await fetch(path, { method, headers: headers(token, extra), body: body && JSON.stringify(body) });
  const data = response.status === 204 ? null : await response.json().catch(() => null);
  if (!response.ok) {
    const detail = Array.isArray(data?.detail) ? data.detail.map((d) => d.msg).join("; ") : null;
    // `data` carries the stable error code, which the screens turn into plain language.
    throw Object.assign(new Error(data?.message || detail || response.statusText), { status: response.status, data });
  }
  return data;
}

// EventSource cannot send an Authorization header, so read the SSE stream with fetch.
export async function events(path, { token, body, signal, onEvent }) {
  const response = await fetch(path, {
    method: body ? "POST" : "GET",
    headers: headers(token),
    body: body && JSON.stringify(body),
    signal,
  });
  if (!response.ok) throw Object.assign(new Error(`Request failed (${response.status})`), { status: response.status });
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return;
    buffer += value;
    const parts = buffer.split("\n\n");
    buffer = parts.pop(); // the last piece may be half a message
    for (const part of parts) if (part.startsWith("data: ")) onEvent(JSON.parse(part.slice(6)));
  }
}
