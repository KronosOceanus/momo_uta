// pywebview injects the API asynchronously. Resolve it when handling the action.
export function desktopApi() {
  return window.pywebview?.api;
}
