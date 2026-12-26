/** Writes to the page often: a page that gets nothing is stopped, not only late. */
setInterval(() => self.postMessage(0), 5);
