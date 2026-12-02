import type { Locale } from "./types";

const MESSAGES = {
  en: {
    loading: "Loading…",
    tap_to_reveal: "Tap to reveal",
    again: "Again",
    hard: "Hard",
    good: "Good",
    easy: "Easy",
    know_it: "✓ I know it",
    listen: "Listen",
    marked_known: "Marked as known",
    undo: "Undo",
    progress: "{done} / {total}",
    done_title: "All done!",
    done_body: "You reviewed {count} cards.",
    done_next: "Next review: {when}",
    done_none: "Nothing else is due right now.",
    load_more: "Load more",
    close: "Close",
    blocked: "Your access to this bot is disabled. Contact the bot administrator if this looks wrong.",
    login_title: "Sign in",
    login_body: "Send /login to the bot in Telegram and enter the code from its reply.",
    login_code: "6-digit code",
    login_submit: "Sign in",
    login_invalid: "Wrong or expired code. Send /login to the bot again.",
    login_throttled: "Too many attempts. Wait a minute and try again.",
    refresh: "Refresh",
    logout: "Sign out",
    error_generic: "Something went wrong.",
    retry: "Retry",
    tab_review: "Review",
    tab_add: "Add",
    add_placeholder: "A word or phrase in {source} or {target}",
    add_translate: "Translate",
    add_choose: "Tap a translation to save it as a card:",
    add_saved: "Saved: {source} — {target}",
    add_first_review: "First review in {in}.",
    add_expired: "This translation is no longer available. Translate it again.",
    add_failed: "Couldn't translate: {error}",
    tab_words: "Wordbank",
    tab_settings: "Settings",
    words_books: "Wordbank",
    words_book_default: "Topic dictionary",
    words_back: "‹ Back",
    words_count: "{n} words",
    words_progress: "{added} / {total}",
    words_in_cards: "Already in your cards: {added} of {total}",
    words_add_selected: "Add selected ({n})",
    words_select_all: "Select all",
    words_select_none: "Clear selection",
    words_all_added: "All words of this topic are in your cards.",
    words_added: "Added: {added}. Already had: {skipped}.",
    words_enriched: "Cards that got grammar and examples: {n}.",
    words_folded: "Added to other cards as a further answer: {n}.",
    words_unavailable: "The wordbank is not available right now.",
    settings_language: "Language",
    settings_reminders: "Reminders",
    settings_reminders_1: "Once a day ({times})",
    settings_reminders_2: "Twice a day ({times})",
    settings_reminders_3: "3 times a day ({times})",
    settings_timezone: "Time zone",
    settings_timezone_unset: "Not set (UTC)",
    settings_timezone_device: "Use this device's: {zone}",
    settings_timezone_hint: "Reminders follow this time zone.",
    settings_saved: "Saved",
    settings_failed: "Couldn't save: {error}",
    settings_pair: "Language pair: {source} ↔ {target}",
    push_title: "Notifications",
    push_enable: "Turn on notifications",
    push_disable: "Turn off",
    push_test: "Send a test",
    push_on: "On: reminders come to this device instead of Telegram.",
    push_off_hint: "Get reminders on this device instead of in Telegram.",
    push_denied: "Notifications are blocked. Allow them for this app in the phone's or browser's settings.",
    push_unsupported: "This browser can't show notifications. On iPhone (iOS 16.4+), add the app to the Home Screen and open it from there.",
    push_test_sent: "Sent. It should arrive in a few seconds.",
    push_test_none: "No device took it. Turn notifications off and on again.",
    push_failed: "Couldn't change notifications: {error}",
    unit_minutes: "{n}m",
    unit_hours: "{n}h",
    unit_days: "{n}d",
    unit_months: "{n}mo",
    unit_years: "{n}y",
  },
  ru: {
    loading: "Загрузка…",
    tap_to_reveal: "Нажмите, чтобы открыть",
    again: "Снова",
    hard: "Трудно",
    good: "Хорошо",
    easy: "Легко",
    know_it: "✓ Уже знаю",
    listen: "Послушать",
    marked_known: "Отмечено как известное",
    undo: "Отменить",
    progress: "{done} / {total}",
    done_title: "Готово!",
    done_body: "Повторено карточек: {count}.",
    done_next: "Следующее повторение: {when}",
    done_none: "Больше ничего не требует повторения.",
    load_more: "Загрузить ещё",
    close: "Закрыть",
    blocked: "Доступ к боту отключён. Если это ошибка, напишите администратору бота.",
    login_title: "Вход",
    login_body: "Отправьте боту в Telegram команду /login и введите код из ответа.",
    login_code: "Код из 6 цифр",
    login_submit: "Войти",
    login_invalid: "Код неверный или устарел. Отправьте боту /login ещё раз.",
    login_throttled: "Слишком много попыток. Подождите минуту и попробуйте снова.",
    refresh: "Обновить",
    logout: "Выйти",
    error_generic: "Что-то пошло не так.",
    retry: "Повторить",
    tab_review: "Повторение",
    tab_add: "Добавить",
    add_placeholder: "Слово или фраза ({source} или {target})",
    add_translate: "Перевести",
    add_choose: "Нажмите на перевод, чтобы сохранить карточку:",
    add_saved: "Сохранено: {source} — {target}",
    add_first_review: "Первое повторение через {in}.",
    add_expired: "Этот перевод больше недоступен. Переведите ещё раз.",
    add_failed: "Не удалось перевести: {error}",
    tab_words: "Словари",
    tab_settings: "Настройки",
    words_books: "Словари",
    words_book_default: "Тематический словарь",
    words_back: "‹ Назад",
    words_count: "Слов: {n}",
    words_progress: "{added} / {total}",
    words_in_cards: "Уже в ваших карточках: {added} из {total}",
    words_add_selected: "Добавить выбранные ({n})",
    words_select_all: "Выбрать все",
    words_select_none: "Снять все",
    words_all_added: "Все слова этой темы уже в ваших карточках.",
    words_added: "Добавлено: {added}. Уже были: {skipped}.",
    words_enriched: "Карточек, получивших грамматику и примеры: {n}.",
    words_folded: "Добавлено в другие карточки как ещё один ответ: {n}.",
    words_unavailable: "Словари сейчас недоступны.",
    settings_language: "Язык",
    settings_reminders: "Напоминания",
    settings_reminders_1: "Раз в день ({times})",
    settings_reminders_2: "2 раза в день ({times})",
    settings_reminders_3: "3 раза в день ({times})",
    settings_timezone: "Часовой пояс",
    settings_timezone_unset: "Не задан (UTC)",
    settings_timezone_device: "Как на устройстве: {zone}",
    settings_timezone_hint: "Напоминания приходят по этому часовому поясу.",
    settings_saved: "Сохранено",
    settings_failed: "Не удалось сохранить: {error}",
    settings_pair: "Языковая пара: {source} ↔ {target}",
    push_title: "Уведомления",
    push_enable: "Включить уведомления",
    push_disable: "Выключить",
    push_test: "Проверить",
    push_on: "Включены: напоминания приходят на это устройство вместо Telegram.",
    push_off_hint: "Напоминания будут приходить на это устройство, а не в Telegram.",
    push_denied: "Уведомления запрещены. Разрешите их для этого приложения в настройках телефона или браузера.",
    push_unsupported: "Этот браузер не показывает уведомления. На iPhone (iOS 16.4+) добавьте приложение на экран «Домой» и откройте его оттуда.",
    push_test_sent: "Отправлено. Уведомление придёт через несколько секунд.",
    push_test_none: "Ни одно устройство его не приняло. Выключите и снова включите уведомления.",
    push_failed: "Не удалось изменить уведомления: {error}",
    unit_minutes: "{n} мин",
    unit_hours: "{n} ч",
    unit_days: "{n} д",
    unit_months: "{n} мес",
    unit_years: "{n} г",
  },
} as const satisfies Record<Locale, Record<string, string>>;

export type MessageKey = keyof (typeof MESSAGES)["en"];

export function t(locale: Locale, key: MessageKey, params: Record<string, string | number> = {}): string {
  const table = MESSAGES[locale] ?? MESSAGES.en;
  let text: string = table[key] ?? MESSAGES.en[key];
  for (const [name, value] of Object.entries(params)) {
    text = text.replaceAll(`{${name}}`, String(value));
  }
  return text;
}

export function formatDateTime(iso: string, timeZone: string, locale: Locale): string {
  const date = new Date(iso);
  try {
    return new Intl.DateTimeFormat(locale, { timeZone, dateStyle: "medium", timeStyle: "short" }).format(date);
  } catch {
    return new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short" }).format(date);
  }
}

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

// "10m", "5h", "4d", "3mo", "1y": how far away a grade would send the card, for the button labels.
export function formatInterval(ms: number, locale: Locale): string {
  if (ms < HOUR) return t(locale, "unit_minutes", { n: Math.max(1, Math.round(ms / MINUTE)) });
  if (ms < DAY) return t(locale, "unit_hours", { n: Math.round(ms / HOUR) });
  const days = Math.round(ms / DAY);
  if (days < 30) return t(locale, "unit_days", { n: days });
  if (days < 365) return t(locale, "unit_months", { n: Math.round(days / 30) });
  return t(locale, "unit_years", { n: Math.round(days / 365) });
}
