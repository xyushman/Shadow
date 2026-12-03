// Small helpers shared by the screenshot queue.

/**
 * A failed analysis should not throw the user's screenshots away when the
 * failure was only a timeout: they almost always want to retry the same frames
 * (often with fewer of them). The backend marks timeouts with error="timeout";
 * the client-side watchdog marks them with keepQueue=true.
 *
 * @param {{success?: boolean, error?: string, keepQueue?: boolean}|null|undefined} result
 * @returns {boolean} true when the queue should survive this result
 */
export function shouldKeepScreenshotQueue(result) {
    if (!result) return false;
    if (result.keepQueue) return true;
    return result.error === 'timeout';
}
