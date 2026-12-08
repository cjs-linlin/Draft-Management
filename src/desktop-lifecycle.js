// Runs in the original product closure. Keep the supplied HTML itself unchanged.
window.draftboxPrepareClose = async () => {
  try {
    await saveChain;
    if (!db || !storeOK) {
      window.chrome.webview.postMessage('draftbox-close-failed');
      return;
    }
    if (folder && !folderNeedsPermission) await queueFolder();
    await saveChain;
    window.chrome.webview.postMessage('draftbox-close-ready');
  } catch (error) {
    console.error(error);
    window.chrome.webview.postMessage('draftbox-close-failed');
  }
};
