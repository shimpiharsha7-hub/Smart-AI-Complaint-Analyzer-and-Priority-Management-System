# Sending OTP emails from your own Gmail (no Brevo, works on Render free plan)

Render's free plan blocks SMTP ports, so Gmail SMTP cannot work there. Instead, a small
Google Apps Script runs inside your Gmail account and sends the email. Django calls it
over normal HTTPS, which Render allows.

- Cost: free. No domain or third-party email service needed.
- Limit: a free Gmail account can email about **100 recipients per day** (enough for a project demo).
- Emails come from your Gmail address.

## 1. Create the script

1. Go to https://script.google.com while signed in to the Gmail you want to send from.
2. Click **New project**. Name it `SmartComplaint Mailer`.
3. Delete everything in `Code.gs` and paste this. Change `SECRET` to your own long random text.

```javascript
const SECRET = "change-this-to-a-long-random-string";

function doPost(e) {
  try {
    const d = JSON.parse(e.postData.contents);
    if (d.secret !== SECRET) return reply({ ok: false, error: "forbidden" });
    if (!/^[^@,\s]+@mmpolytechnic\.com$/i.test(d.to)) return reply({ ok: false, error: "only mmpolytechnic.com emails allowed" });
    const options = { name: d.name || "SmartComplaint" };
    if (d.html) options.htmlBody = d.html;
    MailApp.sendEmail(d.to, d.subject, d.body, options);
    return reply({ ok: true });
  } catch (err) {
    return reply({ ok: false, error: String(err) });
  }
}

function reply(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj))
    .setMimeType(ContentService.MimeType.JSON);
}

// Run this once from the editor to give the script permission to send email.
function testSend() {
  MailApp.sendEmail(Session.getActiveUser().getEmail(), "Mailer test", "It works!");
}
```

4. Click **Save**.

## 2. Give it permission

1. In the function dropdown at the top, choose `testSend` and click **Run**.
2. Google asks for permission. Click **Review permissions**, choose your account,
   then **Advanced → Go to SmartComplaint Mailer (unsafe)** → **Allow**.
   (It says "unsafe" only because you wrote the script yourself and Google hasn't reviewed it.)
3. Check your inbox for the "Mailer test" email.

## 3. Deploy it as a web app

1. Click **Deploy → New deployment**.
2. Click the gear icon next to "Select type" and choose **Web app**.
3. Set **Execute as: Me** and **Who has access: Anyone**.
4. Click **Deploy** and copy the **Web app URL** (it ends in `/exec`).

"Anyone" is safe here because the script refuses every request without your secret.

If you edit the script later, use **Deploy → Manage deployments → Edit → Version: New version**
so the same URL keeps working.

## 4. Add it to Render

In your Render service, open **Environment** and add:

| Key | Value |
|---|---|
| `GMAIL_SCRIPT_URL` | the `/exec` URL from step 3 |
| `GMAIL_SCRIPT_SECRET` | the same secret you put in the script |

Remove `BREVO_API_KEY` if you added it (Brevo takes priority when both are set).
Save. Render redeploys, and email OTP turns on automatically.

## Troubleshooting

- **"Gmail script refused the email: forbidden"** in Render logs: the secret on Render does not
  match the one in the script.
- **"unexpected reply"** with HTML in it: the deployment access is not "Anyone", or you used the
  `/dev` URL instead of `/exec`.
- **"Service invoked too many times for one day: email"**: the daily Gmail limit is used up; it
  resets 24 hours after the first email.
- Email not arriving: check the spam folder.
