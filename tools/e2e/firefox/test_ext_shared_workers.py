"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_shared_workers.js.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS, FirefoxTest

BACKGROUND = JS(r'''async function () {
  const worker = new SharedWorker("worker.js");
  await new Promise(resolve => {
    worker.port.onmessage = resolve;
    worker.port.postMessage("bgpage->worker");
  });
  browser.test.sendMessage("test-shared-worker:done");
}''')

WORKER = JS(r'''function () {
  self.onconnect = evt => {
    const port = evt.ports[0];
    port.onmessage = () => port.postMessage("worker-reply");
  };
}''')


class SharedWorkersTest(FirefoxTest):
    def test_01_spawn_shared_worker(self):
        extension = self.load_extension(
            background=BACKGROUND,
            files={
                'worker.js': WORKER,
            })
        extension.startup()
        extension.await_message('test-shared-worker:done')
        extension.unload()
