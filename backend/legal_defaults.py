"""
Default legal / policy content for Oakbridge Publishing (Markdown).

Terms, Refund & Cancellation and Shipping reflect Oakbridge's existing
(counsel-reviewed) policy language carried over from oakbridge.in. Privacy and
Cookie are drafted to align with India's Digital Personal Data Protection Act,
2023 (DPDP Act) and the Consumer Protection (E-Commerce) Rules, 2020. They are
NOT legal advice — have them reviewed by counsel before go-live and confirm the
[bracketed] items (especially the Grievance Officer's name and the effective
date). All pages are editable from Admin -> Legal, which overrides these defaults.
"""

_ENTITY = "Oakbridge Publishing Pvt. Ltd."
_ADDR = "934, Tower B3, Sohna–Gurgaon Rd, Sector 49, Spaze iTech Park, Gurugram, Haryana 122018, India"
_GSTIN = "06AACCO5406D1ZW"
_EMAIL = "info@oakbridge.in"
_PHONE = "+91 88003 37299"
_SITE = "https://oakbridge.in"
_GRIEVANCE = "Bhupendra Yadav"
# Effective date shown at the top of every policy. Update when a policy materially
# changes — the Consumer Protection (E-Commerce) Rules expect a dated version.
_UPDATED = "24 July 2026"
# Terms, Privacy and Cookie were revised for the DPDP Act 2023 / DPDP Rules 2025
# and the email + WhatsApp marketing system (Oct 2026). Refund / Shipping keep
# their own date. Not legal advice — counsel should review before relying on it.
_UPDATED_DPDP = "12 October 2026"
# The Privacy Notice alone was revised again on 13 Oct 2026 (job applications
# added; consent records at sign-up, checkout, submissions and careers).
_UPDATED_PRIVACY = "30 December 2026"
# 30 Dec 2026: §2.14 (workshop registrations started). Told to the person on the
# form itself, before they press Continue, and nothing about existing accounts
# changes, so the agreement version below stays and nobody is asked again.
# 19 Oct 2026: §2.10 now names the 30-day "where you first came from" memory and
# the anonymous visit counts; the Cookie Policy lists the storage keys. Both are
# governed by the COOKIE BANNER's analytics choice (or need no consent at all),
# not by the account agreement — so the agreement version stays at 13 Oct and
# nobody is asked to re-accept for a clarification.
# 21 Dec 2026: §2.13 (Oakbridge Academy activity of signed-in visitors) is a NEW
# use of account data, so the agreement version moves too — each signed-in
# customer is asked once to read and accept the updated notice.
_AGREEMENT_VERSION = "21 December 2026"
_UPDATED_COOKIE = "22 December 2026"
# What a person agrees to is "the Privacy Notice as dated": stored with every
# consent record (sign-up, checkout, careers, submissions), and an account
# whose last agreement is older than this is asked once to read the update.
POLICY_VERSION = _AGREEMENT_VERSION

TERMS = f"""\
_Last updated: {_UPDATED_DPDP}_

**{_ENTITY}** (hereinafter referred to as "Oakbridge") is the sole and absolute
owner of the website {_SITE} (the "Site") and offers the visitor(s)/user(s)
("You") the use of the Site, which includes the content and community services
offered through the Site via any mobile or internet-connected device or otherwise
(the "Service"). This Service is provided on an 'As Is' basis and is continually
under development.

These Terms of Use ("Terms") constitute a legally binding agreement between You
and Oakbridge regarding your use of the Site and any Services offered by Oakbridge,
including but not limited to delivery of content via the Site or any Service.

By accessing this Site, you automatically confirm your acknowledgment and
acceptance of these Terms, which shall apply to You while hosting, publishing,
sharing, transacting, displaying or uploading information or views related directly
or indirectly to the Site or Services provided by Oakbridge. Accepting these Terms
is **not** consent to any use of your personal data: that is governed by our
[Privacy Policy](/privacy), and wherever we rely on consent we ask for it
separately, with nothing pre-ticked.

You hereby represent and warrant to Oakbridge that you are at least eighteen (18)
years of age or above and are capable of entering, performing and adhering to these
Terms and that you agree to be bound by the following terms and conditions.
Accounts, orders, submissions and subscriptions are for adults only. A person under
18 may browse the Site, but any purchase or account for them must be made by a
parent or legal guardian in the parent's or guardian's own name. We do not knowingly
collect a child's personal data; if we learn that we have done so without verifiable
parental consent, we will delete it.

Oakbridge may add, change or update these Terms from time to time, entirely at its
own discretion. You are responsible for checking these Terms periodically to remain
in compliance with them. Your use of the Site after any amendment to the Terms
shall constitute your acceptance of the amended Terms and you thereby agree to be
bound by such change(s)/revision(s). Changes to these Terms never extend what we do
with your personal data: a new purpose needs a fresh notice and, where required,
your fresh consent.

Please also read our [Refund & Cancellation Policy](/refund-policy),
[Shipping & Delivery Policy](/shipping-policy), [Privacy Policy](/privacy) and
[Cookie Policy](/cookie-policy), which form part of these Terms.

## Copyright and Trademarks
Unless otherwise stated, copyright and all intellectual property rights in all
content/material presented on the Site (including but not limited to text, audio,
video or graphical images), trademarks and logos appearing on this Site are the
property of Oakbridge or such third party which may own the mark, and are protected
under applicable laws of the land. You agree not to use any framing techniques to
enclose any trademark or logo or other proprietary information of Oakbridge or any
third party; or remove, conceal or obliterate any copyright or other proprietary
notice or any credit-line or date-line or other mark or source identifier included
on the Site/Service, including without limitation, the size, colour, location or
style of all proprietary marks. Any infringement shall be subjected to legal
prosecution.

## Limited Permission to Copy
Oakbridge grants you permission to only access and make personal use of the Site,
and You agree not to, directly or indirectly, download or modify / alter / change /
amend / vary / transform / revise / translate / copy / publish / distribute or
otherwise disseminate any content on the Site/Service, except with the express
consent of Oakbridge. However, you may print or download extracts from these pages
for your personal / individual, non-commercial use only. You must not retain any
copies of these pages saved to disk or to any other storage medium except for the
purposes of personal / individual, non-commercial use.

No part of the Site may be reproduced or transmitted to or stored in any other
website, nor may any of its pages or part thereof be disseminated in any electronic
or non-electronic form, nor included in any public or private electronic retrieval
system or service without prior written permission. Requests for distribution or to
republish the content/materials provided in this Site should be addressed to
{_EMAIL}.

## No Unlawful or Prohibited Use
As a condition of your use of the Services, you will not use the Services for any
purpose that is unlawful under the present laws of the land.

## Changes
Oakbridge reserves the right to suspend, cancel or discontinue any or all products
or services at any time without notice, and to make modifications and alterations
in any or all of the content, products and services contained on the Site without
prior notice.

## Purchases, Cancellations & Refunds
Once an order has been placed and dispatched, it cannot be returned and **no
refunds will be made**, except where an item arrives damaged, defective or
incorrect. Full details are set out in our
[Refund & Cancellation Policy](/refund-policy).

## Limitation of Liability
To the fullest extent permitted by applicable law, Oakbridge specifically disclaims
any liability (whether based in contract, tort, strict liability or otherwise) for
any direct, indirect, incidental, consequential or special damages arising out of or
in any way connected with access to or use of the Site, including liability
associated with any viruses which may infect your computer equipment. Nothing in
these Terms limits any right you have, or any liability we cannot exclude, under the
Consumer Protection Act, 2019, the Digital Personal Data Protection Act, 2023 or any
other law.

## Due Care
Due care has been taken while providing the information available on this Site.
Oakbridge holds no responsibility for any mistake that may have inadvertently crept
in.

## Grievance Redressal
Any complaints or concerns with regard to content and/or comment, an order, your
personal data or a breach of these Terms may be sent by email to the Grievance
Officer, {_GRIEVANCE}, at {_EMAIL}, or by phone on {_PHONE}. Please include your
name, contact details and order number (if any). We acknowledge every complaint
within 48 hours and aim to resolve it within one month of receipt. For complaints
about personal data, see also section 10 of our [Privacy Policy](/privacy).

## Arbitration
Any dispute arising out of or in connection with this agreement, including any
question regarding its existence, amendment, validity or termination, shall be
referred to and resolved by arbitration in accordance with the Indian Arbitration &
Conciliation Act, 1996. The arbitration shall be a "documents only", evidence
through affidavits "fast track" arbitration. The Tribunal shall consist of one (1)
arbitrator appointed by mutual agreement of the parties or, failing agreement,
in accordance with the Arbitration & Conciliation Act, 1996. The exclusive seat of arbitration shall be
New Delhi, India, and the language of the arbitration shall be English. This
agreement shall be governed by and construed in accordance with the laws of India.
User access to and use of the Site is subject to all applicable Indian laws.
Nothing in this clause takes away your right as a consumer to approach a Consumer
Commission under the Consumer Protection Act, 2019, or the Data Protection Board of
India under the Digital Personal Data Protection Act, 2023.

## Jurisdiction
In respect of all matters/disputes arising out of, in connection with or in
relation to this agreement, only the Courts at New Delhi, India shall have
jurisdiction.
"""

PRIVACY = f"""\
_Last updated: {_UPDATED_PRIVACY}_

This Privacy Notice explains how **{_ENTITY}** ("we", "us"), as the Data Fiduciary,
collects, uses, shares and protects your personal data when you use {_SITE}, buy from
us, or hear from us by email or WhatsApp. It is written to meet India's Digital
Personal Data Protection Act, 2023 (DPDP Act) and the Digital Personal Data
Protection Rules, 2025. You can ask for this notice in English or in any language
listed in the Eighth Schedule to the Constitution by writing to {_EMAIL}.

## 1. Who is responsible
{_ENTITY}, {_ADDR}. GSTIN {_GSTIN}. Questions about your data:
{_GRIEVANCE} (Grievance Officer), {_EMAIL}, {_PHONE}.

## 2. What we collect, why, and on what basis
We collect only what each purpose needs. Each item below lists the data, the
purpose, and the basis under the DPDP Act: your **consent**, or a **legitimate use**
under section 7 (for example, data you give us voluntarily for a specific purpose,
or that we must keep by law).

**2.1 Your account.** Name, email address, mobile number, password (stored only as a
one-way hash) and whether your email or mobile has been verified with a one-time
code. *Purpose:* create and run your account, sign you in, keep it secure.
*Basis:* consent, which you give when you register.

**2.2 Orders and invoices.** Billing and shipping name, phone, address, GSTIN (if you
give one), the items and amounts, and the payment reference from our payment partner.
*Purpose:* take payment, deliver your order, issue invoices, handle returns and
support. *Basis:* legitimate use (you gave the data to buy from us) and our legal
obligations under tax and company law.

**2.3 Order messages.** Your email address and mobile number. *Purpose:* order
confirmation, dispatch and tracking, delivery updates, password and verification
codes. On WhatsApp only if you ticked "WhatsApp me order updates" at checkout.
*Basis:* legitimate use for email/SMS service messages; consent for WhatsApp.

**2.4 Marketing email.** Your email address and name, and a record of your consent
(when, where and how you agreed, for example the checkout tick-box, our newsletter
form with a confirmation email, or a sign-up sheet at one of our events). We also
record what happens to the emails we send you: whether each one was delivered,
bounced or opened, which links you clicked, whether you unsubscribed, and whether an
order followed (we tag our own links so a purchase can be linked to the email).
*Purpose:* tell you about new titles, events and offers, and send only what is
useful. *Basis:* consent, which you can withdraw at any time (section 3).

**2.5 Marketing WhatsApp.** Your mobile number and name, your consent record, and
delivery/read status of our messages. *Purpose:* cart reminders and new-release news,
only if you ticked "Also WhatsApp me cart reminders and new-release news".
*Basis:* consent.

**2.6 Checking email addresses before we send marketing.** To avoid emailing
addresses that do not work, we check the address format, whether its domain receives
email and whether it is a throwaway address; we ask Amazon Web Services (Amazon SES
Email Validation) whether the mailbox is likely to exist; and we keep a confidence
score from these checks and from past delivery results. These checks decide only **whether we send you marketing email**. We make no other decision
about you from them. *Basis:* the consent you gave to receive marketing.

**2.7 Contacts we receive from events or partners.** If you gave your details at an
event, fair or seminar run by us or with a partner and agreed to hear from us, we
record where and how you agreed. Every message lets you unsubscribe in one click, and
we may first ask you to confirm that you still want to hear from us. If you did not
agree, we do not send you marketing.

**2.8 Submissions, reviews and requests.** Manuscript submissions (name, contact,
affiliation, synopsis, bio), product reviews (shown publicly with the name you
give), waitlist and "notify me when in stock" requests, and contact-form messages.
*Purpose:* respond to you and do what you asked. *Basis:* legitimate use (you gave the
data for that purpose); consent where we ask for it.

**2.9 Our AI assistant (Asterisk).** Your messages and, if you are signed in (or open
the chat from the button in your order email), a summary of your own orders.
*Purpose:* answer your question, keep an internal record of it, and — from your saved
conversations — train and improve the assistant's answers. We save each conversation with email addresses, phone numbers
and similar numbers masked out; if you are signed in it is linked to your account so
our support team can help you, and only staff specifically authorised can read it.
*Basis:* consent (you choose to use it).

**2.10 Analytics and session recording.** Only if you allow them in our cookie
banner: pages viewed, titles browsed and where people get stuck (analytics), the
link or email you first came to us from, remembered in your browser for up to 30
days so a later order can be credited to it (analytics), and, separately, a
recording of how pages were used with everything you type and all personal details
masked (session recording). *Basis:* consent. See our [Cookie Policy](/cookie-policy).

Without your consent we still keep simple counts of visits and shopping steps (for
example "a visit from a search engine, on a phone, that opened checkout"). These use
no cookies, store nothing in your browser beyond the current tab, and record nothing
that identifies you — not your IP address, not your account. *Basis:* legitimate
use, to run and improve the Site.

**2.11 Security logs.** IP address, device/browser details and actions taken, to
keep the Site and your data safe and to investigate misuse. *Basis:* legitimate use
and the security duties in the DPDP Rules.

**2.12 Job applications.** Name, mobile number, email address, the role you apply
for and your CV, from our Careers page. *Purpose:* consider your application and
contact you about it and similar roles. *Basis:* consent, which you give with the
tick-box on the form. Only the people hiring can open CVs.

**2.13 Oakbridge Academy activity.** When you visit our Academy pages while signed
in, we record which Academy pages you visit, which buttons you click and how far you
get in registering for a programme, with the date, linked to your account.
*Purpose:* understand your interest in Oakbridge Academy and suggest relevant
programmes. We email you about Academy programmes only if you have agreed to receive
marketing email from us (§2.4). If you are not signed in, we only count visits and
clicks anonymously, with nothing that identifies you (as in §2.10). *Basis:*
consent, which you give when you accept this Privacy Notice for your account. You
can withdraw it at any time (§3): we will delete this record and stop recording
your Academy activity.

**2.14 Workshop registrations you start.** When you press Continue on the first step
of a workshop registration, we save the first attendee's name, email address and
WhatsApp number, the number of seats and how far the registration got. *Purpose:*
help you finish the booking, and understand where people stop. We send a reminder
only if you tick the box asking for one, or have agreed to marketing email from us
(§2.4), and at most once by email and once on WhatsApp. If you do not book, these
details are deleted 30 days after your last visit to the form; if you do, they become
part of your booking. *Basis:* you give them to us for this purpose; the reminder is
by consent. Email us at any time to have them deleted sooner.

**Payments:** card, UPI and bank details are entered on and processed by **Razorpay**.
We never receive or store your full payment credentials.

## 3. Withdrawing consent — as easy as giving it
- **Marketing email:** the "Unsubscribe" link at the bottom of every email (one
  click, effective immediately), or email {_EMAIL}.
- **Marketing WhatsApp:** reply **STOP**, or email {_EMAIL}; we act on your request
  within 48 hours.
- **Analytics / session recording:** "Cookie preferences" at the bottom of any page.
- **Your account and everything else:** email {_EMAIL}.

Withdrawing consent does not affect what was done before, and we then stop that
processing unless the law requires us to keep the data. You may also give, manage or
withdraw consent through a Consent Manager registered with the Data Protection Board
of India once such services are available.

## 4. Who we share your data with
We never sell personal data. We share it only with service providers who process it
on our instructions, under contracts with confidentiality and security obligations:
- **Razorpay** — payments.
- **Resend** — order, account and verification emails, and their delivery status.
- **Amazon Web Services** — Amazon SES (marketing emails and their delivery, bounce
  and complaint reports; email-address validation) and Amazon S3 (file storage,
  including invoices).
- **Interakt**, with **Meta (WhatsApp)** — WhatsApp order updates and, if you opted in,
  marketing messages.
- **MSG91** — one-time verification codes by SMS.
- **Groq** — the AI provider behind our assistant.
- **PostHog** — analytics and session recording, only with your consent.
- **MongoDB Atlas** — our database; **Render** and **Vercel** — hosting for our
  servers and website.
- **DTDC** and other courier partners — delivering your orders.
- Government authorities, regulators or courts, where the law requires it.

## 5. Where your data is processed
Some of these providers store or process data outside India, including in the
United States. We transfer data only as the DPDP Act permits and comply with any
restrictions the Government of India notifies on transfers to particular countries.

## 6. How long we keep it
- **Account data:** while your account is open; deleted or anonymised within 90 days
  of an erasure request, unless the law requires us to keep part of it.
- **Orders and invoices:** for 8 years, as tax and company law require.
- **Marketing data:** until you unsubscribe or withdraw your consent, or your address
  stops working. After that we keep only a minimal "do not contact" record so
  we never message you again by mistake. If you ask us to erase you, we keep only a
  one-way fingerprint of your email address for the same reason — not the address.
- **Submissions and enquiries:** as long as needed to respond and to follow up,
  then deleted.
- **Job applications:** while we consider you for the role and similar openings,
  then deleted; sooner if you ask us at {_EMAIL}.
- **Security logs:** at least one year, as the DPDP Rules require.
- **Conversations with our AI assistant:** one year from your last message, then
  deleted automatically; sooner if you ask us at {_EMAIL}.

## 7. Security and data breaches
We protect your data with encrypted connections (HTTPS), password hashing, access
controls with role-based permissions and audit logs, private file storage, and
limits on who can see what. No system is perfectly secure. If a personal data breach
affects you, we will tell you without delay — what happened, the likely
consequences, what we are doing, and what you can do — and we will report it to the
Data Protection Board of India within 72 hours of becoming aware of it, as the DPDP
Rules require.

## 8. Your rights
Under the DPDP Act you can:
- **Access** — a summary of the personal data we process about you, what we do with
  it, and who we have shared it with;
- **Correct, complete or update** it;
- **Erase** it, unless the law requires us to keep it;
- **Withdraw consent** at any time (section 3);
- **Grievance redressal** — complain to us (section 10) and then, if unresolved, to
  the Data Protection Board of India;
- **Nominate** someone to exercise these rights if you die or become unable to.

Email {_EMAIL} from the address we hold for you (or tell us how to verify you). We
may ask for proof of identity before acting. We acknowledge requests within 48 hours
and respond within 30 days, and in any case within the period the DPDP Rules allow.

## 9. Children
The Site is not directed at children, and accounts, orders and subscriptions are for
adults (18+) only; a parent or guardian may buy for a child in their own name. We do
not knowingly process a child's personal data without verifiable parental consent,
and we never track, monitor the behaviour of, or target advertising at children. If
we learn that we hold a child's data without such consent, we delete it.

## 10. Grievance Officer and complaints
{_GRIEVANCE}, Grievance Officer, {_ENTITY}, {_ADDR}. Email: {_EMAIL}.
Phone: {_PHONE}. We acknowledge complaints within 48 hours and aim to resolve them
within one month, in line with the DPDP Rules and the Consumer Protection
(E-Commerce) Rules, 2020. If you are not satisfied with our response, you may
complain to the Data Protection Board of India.

## 11. Changes to this notice
We will update this notice when what we do changes, with a new "Last updated" date.
If we want to use your data for a new purpose, we will tell you first and, where the
law requires, ask for your consent again — an earlier "yes" will not be stretched to
cover it.

## 12. Contact
{_ENTITY}, {_ADDR}. {_EMAIL} · {_PHONE}.
"""

REFUND = f"""\
_Last updated: {_UPDATED}_

This Refund & Cancellation Policy applies to purchases from {_SITE}, operated by
**{_ENTITY}**, and should be read with our
[Shipping & Delivery Policy](/shipping-policy).

## 1. All sales are final
Once an order has been placed and dispatched, it cannot be returned and **no
refunds will be made**, except in the limited circumstances set out below, which we
honour in line with the Consumer Protection (E-Commerce) Rules, 2020.

## 2. Cancellation
- You may cancel an order **only before it is dispatched** by emailing {_EMAIL}
  with your order number. If it has not yet shipped, we will cancel it and refund
  you in full.
- No cancellations are possible once the order has been dispatched.

## 3. Damaged, defective or incorrect items
If your order arrives **damaged, defective, or is the wrong item**, you are eligible
for a replacement or refund. Please notify us within **7 days** of delivery at
{_EMAIL} or {_PHONE}, quoting your order number and including a photograph of the
issue. Items must be returned unused and in their original packaging; for such
orders we provide a prepaid return label.

We do **not** accept returns or offer refunds for change of mind, nor for digital
products / eBooks once access has been delivered.

## 4. How refunds are issued
Where a refund is due under this policy, it is credited to your original payment
method via **Razorpay**, typically within **5–7 business days** after we receive and
inspect the returned item. Your bank may take additional time to reflect the credit.

## 5. Failed or duplicate payments
If a payment failed but an amount was debited, it is normally auto-reversed by your
bank within **5–7 working days**. For duplicate charges, email {_EMAIL} and we will
investigate and refund any extra amount.

## 6. Contact
For any cancellation or eligible refund request, email {_EMAIL} with your order
number, or call {_PHONE}.
"""

SHIPPING = f"""\
_Last updated: {_UPDATED}_

This Shipping & Delivery Policy applies to orders placed on {_SITE}, operated by
**{_ENTITY}**.

## 1. General
- We provide **free delivery** on all items.
- The estimated time of delivery is approximately **3–5 working days**.
- We process all deliveries through DTDC, a reputed courier service
  (https://www.dtdc.in).
- If there is no courier service available in your area, we will get in touch with
  you and try to work out a convenient alternate delivery location that is serviced
  by our courier partners.
- All orders are processed within **1–2 business days** (excluding weekends and
  holidays).
- Orders placed after 4:00 pm on weekdays or on weekends will be processed the next
  business day.

## 2. Tracking Orders
- Once your order has been shipped, you will receive an email with the tracking
  information.
- You can track your shipment via the DTDC Courier (https://www.dtdc.in) website
  using the tracking number provided over email.

## 3. Delivery Issues
- **Lost or Stolen Packages:** If your package is marked as delivered but you have
  not received it, please contact our support team at {_EMAIL} or {_PHONE}. We will
  help you track it down.
- **Damaged or Incorrect Orders:** If you receive a damaged or incorrect order,
  please notify us within **7 days** of delivery, and we will arrange for a
  replacement or refund.

## 4. Shipping Locations
We ship to all regions across India.
"""

COOKIE = f"""\
_Last updated: {_UPDATED_COOKIE}_

This Cookie Policy explains how {_SITE}, operated by **{_ENTITY}**, uses cookies and
similar technologies (your browser's local and session storage, and tracking in our
emails), and the choices you have. It forms part of our [Privacy Policy](/privacy).

## 1. Strictly necessary — always on
The Site cannot work without these, so they are not switched off by the banner. They
are first-party only, and are not used for advertising or shared with anyone.

- **oakbridge_token** (local storage) — keeps you signed in. Kept until you sign out.
- **oakbridge_cart_v1** (local storage) — remembers your cart. Kept until you clear
  it or place your order.
- **oakbridge_cookie_consent** (local storage) — remembers your banner choices. Kept
  until you change them.
- **oakbridge_attribution** (session storage) — the campaign tag of the link you
  arrived through (for example one of our emails), so we know which of our own
  campaigns led to an order. Discarded when you close the tab.
- **oakbridge_counted, oakbridge_step_…, oakbridge_acad_…** (session storage) —
  make sure a visit, each shopping step and each step of a workshop registration are
  counted only once in our anonymous visit totals. They hold no personal data and are discarded when you close the tab.
- **oakbridge_staff** (local storage) — set only on a browser where an Oakbridge staff
  account has signed in, so our own team is left out of the visit totals.

The campaign tag holds no personal data. If you place an order during that visit, the
tag is saved with the order so we can measure our own campaigns; it is not shared.

## 2. Optional — only if you switch them on
The banner asks about each of these separately. Nothing is pre-ticked, and rejecting
is one click, exactly like accepting.

**Analytics (PostHog).** Pages opened, titles viewed, and where people run into
trouble while buying. If you agree, PostHog stores an identifier in a first-party
cookie and in local storage (names beginning "ph_") so visits can be counted. If you do
not agree, the analytics script is never downloaded at all.

**Analytics — where you first came from.** If you agree to analytics, we also keep
**oakbridge_attribution_30d** in your browser's local storage: the link or email you
first arrived from (for example "our October newsletter" or "a Google search"), for up
to 30 days, so an order you place later can be credited to it. It holds no personal
data and is not shared. Turning analytics off deletes it straight away.

**Session recording (PostHog).** Off unless you choose it, and only together with
analytics. It records how a page was used — clicks, scrolling, the shape of the page —
so we can see where checkout goes wrong. Everything you type is masked in your browser
before it is sent, and so is text shown about you: your name, address, email and order
details are never captured.

**Marketing.** Advertising and remarketing cookies. **We run none today.** The switch
exists so that we would have to ask you before we ever started.

## 3. Third parties at checkout and in the page
- **Razorpay**, our payment partner, loads its secure checkout when you pay and may
  set its own cookies there to process and protect the payment. These are governed by
  Razorpay's cookie and privacy policies.
- **Google Fonts** supplies the Site's typefaces; your browser requests them from
  Google's servers, which receive your IP address as part of that request. No cookies
  are set for this.

## 4. Tracking in our marketing emails
Our marketing emails (sent only if you opted in) contain a tiny image that tells us
when an email is opened, and links that pass through our own address
(api.oakbridge.in) so we know which link was clicked before taking you to the page.
We use this to learn which emails are useful, to stop mailing people who never open
them, and to measure orders that follow. Some email apps open or load images
automatically, so an "open" is an estimate. You can block images in your email app,
and you can unsubscribe in one click from any marketing email. Our order and account
emails do not contain this open tracking.

## 5. Changing your mind
Select **Cookie preferences** at the bottom of any page. The same choices open again,
and turning something off stops it immediately; withdrawing is as easy as agreeing
was. You can also clear cookies and site storage in your browser settings, which will
sign you out and empty your cart.

## 6. Changes
If we add a genuinely new purpose, we will update this policy and ask you again rather
than treating an earlier "yes" as covering it.

## 7. Contact
Questions about this policy: {_EMAIL}, or our Grievance Officer, {_GRIEVANCE}
({_PHONE}).
"""

LEGAL_DEFAULTS = {
    "terms": TERMS,
    "privacy": PRIVACY,
    "refund": REFUND,
    "shipping": SHIPPING,
    "cookie": COOKIE,
}

LEGAL_META = {
    "terms": "Terms & Conditions",
    "privacy": "Privacy Policy",
    "refund": "Refund & Cancellation Policy",
    "shipping": "Shipping & Delivery Policy",
    "cookie": "Cookie Policy",
}
