export const PROFILE_ID = /^[a-f0-9]{32}$/;
export const PROFILE_BODY_LIMIT = 48 * 1024;
export const MAX_LINKS = 3;
export const MAX_BIO = 240;
export const MAX_TITLE = 60;
export const MAX_URL = 2048;

export function profileWebUrl(value) {
  try {
    const url = new URL(value);
    if (["https:", "http:"].includes(url.protocol) && !url.username && !url.password && url.href.length <= MAX_URL) return url;
  } catch { /* Invalid URL. */ }
  return null;
}

export function validProfileDraft(data) {
  return !!data && Object.keys(data).length === 3 && ["private", "public"].includes(data.visibility)
    && typeof data.bio === "string" && data.bio.length <= MAX_BIO
    && Array.isArray(data.links) && data.links.length <= MAX_LINKS && data.links.every(link =>
      link && Object.keys(link).length === 2 && typeof link.title === "string" && link.title.length <= MAX_TITLE
      && typeof link.url === "string" && link.url.length <= MAX_URL && !!profileWebUrl(link.url));
}

export function validProfile(data, visitor = false) {
  if (!data || typeof data.display_name !== "string" || !data.display_name.trim() || data.display_name.length > 80) return false;
  if (visitor && data.visibility === "private") return true;
  return (visitor ? PROFILE_ID.test(data.profile_id ?? "") : data.profile_id === null || PROFILE_ID.test(data.profile_id ?? ""))
    && validProfileDraft({ visibility: data.visibility, bio: data.bio, links: data.links });
}
