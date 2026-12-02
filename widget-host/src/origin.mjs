/** @param {string} value */
export function isCanonicalHttpOrigin(value) {
  // Restrict the host to DNS names and IPv4 before substituting it into nginx.
  return (
    /^https?:\/\/[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?(?::[0-9]{1,5})?$/.test(value) &&
    URL.canParse(value) &&
    new URL(value).origin === value
  );
}
