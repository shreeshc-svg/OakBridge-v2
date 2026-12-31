"""What changed on oakbridge.in, in words the Order Management Team can use.

The source of the monthly "New Initiatives" and "Updates and Upgrade" drafts
(reports.py). ADD A LINE HERE WITH EVERY PUSH THAT PEOPLE WOULD NOTICE: the
server has no Git history at run time, and commit messages are written for
developers. Newest last. Never reuse or renumber an id: a draft remembers the
ids it has already offered, so a line somebody deleted doesn't come back.

(id, date, kind, area, title, what it means)   kind: "new" | "upgrade"
Only what is live. Nothing about security, staff or customers by name.
"""

CHANGES = (
    ("2612-01", "2026-12-03", "new", "Books", "Book pipeline (OOS)", "Every upcoming book is followed through 13 stages, from agreement to listing, with tasks, due dates and a reason for every date change."),
    ("2612-02", "2026-12-07", "new", "Orders", "Order status in Asterisk", "Customers can ask our chat assistant where their order is, by email link or with their order number and email, instead of writing to us."),
    ("2612-03", "2026-12-07", "new", "Admin", "Asterisk for Admin", "Super admins can ask about orders, customers, stock and sales in plain words."),
    ("2612-04", "2026-12-11", "new", "Stock", "Low and out-of-stock emails", "Chosen staff get an email when a book runs low, and again when it runs out."),
    ("2612-05", "2026-12-14", "new", "Customers", "Customer feedback", "We can ask customers for feedback with a one-tap form. Approved answers appear on the website."),
    ("2612-06", "2026-12-16", "new", "Academy", "Oakbridge Academy and workshop booking", "Customers can book and pay for the DPDP Readiness Lab online. Seats, GST invoices and confirmations are automatic."),
    ("2612-07", "2026-12-21", "new", "Website", "What's new on the homepage", "Cards at the top of the homepage show our latest news, and can be edited in Admin."),
    ("2612-08", "2026-12-22", "new", "Offers", "Festive offers and Christmas look", "An offer can now bring its own theme, top strip and email."),
    ("2612-09", "2026-12-28", "new", "Marketing", "Weekly book update email", "A regular email of new books can go to chosen lists after approval."),
    ("2612-10", "2026-12-29", "new", "Academy", "Automatic eBook codes for workshop buyers", "Each paid attendee gets their own eBook code by email from our eReader. Codes that fail are listed in Admin."),
    ("2612-11", "2026-12-29", "new", "Customers", "Asterisk learns from approved answers", "Questions the chat assistant handled badly are listed for the team. It uses a better answer only after someone approves it."),
    ("2612-12", "2026-12-29", "new", "Reports", "Automatic reports", "The daily sales report and the monthly reports are prepared by the website."),

    ("2612-51", "2026-12-04", "upgrade", "Books", "Book pipeline deadlines", "Due dates count working days, warn the day before, and tell a manager when something is late."),
    ("2612-52", "2026-12-07", "upgrade", "Stock", "Safer new listings", "New titles start with 0 stock, and the same ISBN can't be listed twice as a single book."),
    ("2612-53", "2026-12-08", "upgrade", "Website", "Faster pages", "The homepage loads fewer books at first, and pages reuse saved data."),
    ("2612-54", "2026-12-09", "upgrade", "Admin", "System health screen", "Super admins can see how the website, its background tasks and its database are doing."),
    ("2612-55", "2026-12-10", "upgrade", "Website", "Book page on phones", "The Add to cart button is visible from the first screen."),
    ("2612-56", "2026-12-15", "upgrade", "Admin", "Notification bell", "New orders, messages, submissions, reviews and approvals appear in one place, for the sections each person can open."),
    ("2612-57", "2026-12-15", "upgrade", "Warehouse", "Full stock movement history", "Warehouse movements can be browsed back to the beginning with Load older."),
    ("2612-58", "2026-12-15", "upgrade", "Customers", "Asterisk on phones and tablets", "The chat window fits every screen and stays above the keyboard."),
    ("2612-59", "2026-12-21", "upgrade", "Marketing", "More accurate campaign results", "Clicks made by email security scanners are no longer counted as readers."),
    ("2612-60", "2026-12-23", "upgrade", "Customers", "Asterisk knows book editions", "The chat assistant can compare editions and find the right book."),
    ("2612-61", "2026-12-23", "upgrade", "Website", "Lighter book covers", "28 heavy cover images were made smaller so that pages open faster."),
    ("2612-62", "2026-12-28", "upgrade", "Academy", "Workshop speakers and agenda", "Speakers, sessions and attendee details can be added and corrected in Admin."),
    ("2612-63", "2026-12-29", "upgrade", "Admin", "Old technical logs cleared", "The database went from 72% to about 41% full. Orders and customer records were not touched."),
    ("2612-64", "2026-12-29", "upgrade", "Academy", "Shorter speaker cards", "Speakers on the Academy page now show in small cards, with Read more for longer bios."),
    ("2612-13", "2026-12-30", "new", "Academy", "See who started registering and stopped", "People who fill in the first step of a workshop registration are listed in Admin. Those who agree can be sent one reminder."),
    ("2612-66", "2026-12-30", "upgrade", "Academy", "Editable heading above the speakers", "The heading and line above the speaker cards can be changed in Admin."),
    ("2612-14", "2026-12-30", "new", "Academy", "Workshop ticket across the website", "The workshop has its own section on the homepage, a ticket pop-up (at most 5 times per person, once a day) and a small tab on shop pages."),
    ("2612-65", "2026-12-30", "upgrade", "Website", "Steadier pages", "Pages such as Events, eBooks, Gifting, Careers and the policies no longer blink while loading, and going back to a page no longer shows an older version first."),
    ("2612-67", "2026-12-30", "upgrade", "Website", "Shorter opening on the homepage", "The main picture and headline take about half the height, so the next section shows sooner. The three numbers are bold."),
    ("2612-15", "2026-12-30", "new", "Admin", "The whole homepage from one list", "Every homepage section can be searched, moved, switched on or off and edited in one place. New sections and cards can be added, and anything deleted can be restored for 30 days."),
    ("2612-68", "2026-12-30", "upgrade", "Academy", "Workshop tab on phones", "Tapping the small workshop tab now opens its card on phones and tablets, with a direct link to book a seat."),
    ("2612-69", "2026-12-31", "upgrade", "Academy", "Room for more faculty on the workshop ticket", "The ticket on the homepage and in the pop-up now shows up to five confirmed faculty with photo and name, on phones too. With six or more it shows four and how many more."),
    ("2612-70", "2026-12-31", "upgrade", "Books", "Clear refund promise", "A book that arrives damaged, defective or incorrect is replaced or refunded if we are told within 7 days. The Refund Policy, the book pages and Asterisk now say the same; the 14-day returns line is gone."),
    ("2612-16", "2026-12-31", "new", "Website", "Buy without an account", "Customers can check out without signing in. An order appears in their account if they create one later with the same email. A leftover note about test payments was removed from the checkout page."),
    ("2612-17", "2026-12-31", "new", "Academy", "Send a colleague instead", "Someone who can't attend a workshop can give the seat to a colleague free of charge. Staff change it in Admin and the colleague gets their own confirmation."),
    ("2612-71", "2026-12-31", "upgrade", "Website", "Nothing covers prices and buttons on phones", "The chat button and the workshop tab step aside for prices and order buttons, and the cart is easier to read on phones."),
)
