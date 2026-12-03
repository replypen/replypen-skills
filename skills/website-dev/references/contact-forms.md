# Contact forms on a ReplyPen site

> [!IMPORTANT]
> **North star:** a visitor's message reaches an inbox **the site owner owns**, and nothing else.
> The owner picks the recipient and is responsible for it. Mailing an address that is not theirs
> (someone else's inbox, a list, spam) is misuse: ReplyPen switches the form off and may suspend
> the project.

## How it works

The form posts to `https://app.replypen.com/forms/<project>[/<tenant>]`. ReplyPen checks the origin,
fields and bot check, then mails the message from its own address (Amazon SES), with **Reply-To =
the visitor**. Nothing is stored on the site; the visitor never gets a mail.

## The recipient

- **Set by a ReplyPen project admin**, not in the website repo: in the ReplyPen chat ("send my contact
  form to info@example.com", then **Apply** on the card), or
  `rp project repo set [--tenant <slug>] <site-repo> form_to=<address>` (`rp project repo set --help`).
  Any address the owner owns; it needs no ReplyPen mailbox. Whoever applies it answers for it.
- Empty ⇒ the scope's oldest connected email mailbox (also when ReplyPen is paused there).
- Neither ⇒ every submission fails (`?form_error=server`).
- The address is never in the page or a form field: a visitor or script cannot redirect the mail.
- A member who is not a project admin asks one: the chat says so instead of changing it.

## Best practices

- **Fields:** `email` and `message` required; `name`, `phone`; honeypot `website` (off-screen, never
  `display:none`); `_next` (thank-you path), `_back` (the form's own path, for error redirects). Other
  fields ride along as `label: value`. Never rename fields or the endpoint.
- **Errors:** show Dutch/visitor-language text per `?form_error=email|missing|busy|server|challenge`.
- **Bot check:** Cloudflare Turnstile widget on the page, then the admin sets `form_challenge=turnstile`
  on the site repo. Headless Chromium never gets a token: test in a real browser.
- **Testing:** one real submission, with the owner's OK, marked `TEST` in the name. Layout checks
  never submit.
- **No health or other sensitive data** through the form: it lands in a general inbox.
