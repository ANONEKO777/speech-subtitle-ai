/** The sentences the backend sends about term lists (`backend/core/notices.py`). Each English sentence equals its template. */
export const noticesTerms = {
  "notice.terms.noneOn": "no term list is on for this video: turn one on in Term lists first",
  "notice.terms.noneForLanguage": "the term lists that are on have no {lang} translations to correct with",
  "notice.terms.invalid": "this term list can't be used: {reason}",
  "notice.terms.unreadable": "the term lists file can't be read: {error}",
  "notice.terms.unknownList": "there is no term list {id}",
  "notice.terms.noReport": "there are no {lang} term corrections to review",
} as const;
