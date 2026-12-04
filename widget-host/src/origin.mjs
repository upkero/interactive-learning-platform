/** @param {string} value */
export function isCanonicalHttpOrigin(value) {
  if (!URL.canParse(value)) return false;

  const { hostname, origin, protocol } = new URL(value);
  // CSP host-source syntax requires nonempty host labels.
  return (
    (protocol === "http:" || protocol === "https:") &&
    origin === value &&
    hostname.split(".").every((label) => /^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$/.test(label))
  );
}
