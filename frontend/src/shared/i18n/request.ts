import { getRequestConfig } from "next-intl/server";
import { defaultLocale, locales, type Locale } from "./config";
import en from "./messages/en.json";
import ru from "./messages/ru.json";

const messagesByLocale: Record<Locale, typeof ru> = { ru, en };

export default getRequestConfig(async (request) => {
  // eslint-disable-next-line @typescript-eslint/no-deprecated -- next/root-params requires an experimental flag in Next.js 15.
  const requestedLocale = request.locale ?? (await request.requestLocale);
  const validLocale: Locale = locales.includes(requestedLocale as Locale)
    ? (requestedLocale as Locale)
    : defaultLocale;

  return {
    locale: validLocale,
    messages: messagesByLocale[validLocale],
  };
});
