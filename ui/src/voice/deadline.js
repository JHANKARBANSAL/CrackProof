// A stalled SDK call must never leave the interview stuck on Connecting.
export class ConnectionTimeout extends Error {}
export function deadline(work, message, signal, milliseconds = 18000) {
  return new Promise((resolve, reject) => {
    const abort = () => finish(reject, new ConnectionTimeout("Connection cancelled."));
    const timer = setTimeout(() => finish(reject, new ConnectionTimeout(message)), milliseconds);
    function finish(callback, value) {
      clearTimeout(timer);
      signal?.removeEventListener("abort", abort);
      callback(value);
    }
    signal?.addEventListener("abort", abort, { once: true });
    Promise.resolve(work).then(value => finish(resolve, value), error => finish(reject, error));
    if (signal?.aborted) abort();
  });
}
