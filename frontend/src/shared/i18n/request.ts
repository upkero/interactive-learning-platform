import { getRequestConfig } from "next-intl/server";
import { defaultLocale, locales, type Locale } from "./config";
import en from "./messages/en.json";
import ru from "./messages/ru.json";

const messagesByLocale: Record<Locale, typeof ru> = { ru, en };

export default getRequestConfig(async (options) => {
  // Next.js 15 has no next/root-params API.
  // eslint-disable-next-line @typescript-eslint/no-deprecated
  const requested = options.locale ?? (await options.requestLocale);
  const validLocale: Locale = locales.includes(requested as Locale)
    ? (requested as Locale)
    : defaultLocale;

  return {
    locale: validLocale,
    messages: messagesByLocale[validLocale],
  };
});
