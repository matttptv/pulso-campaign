// Sends the emails of the hosted demo, because free hosting blocks SMTP.
// In script.google.com: paste this, then Deploy > New deployment > Web app, run as yourself, access "Anyone".
// The web app address works like a password. Save it only as MAIL_WEBHOOK in the hosting settings.
function doPost(request) {
  const mail = JSON.parse(request.postData.contents);
  MailApp.sendEmail({ to: mail.to, subject: mail.subject, body: mail.text, htmlBody: mail.html, name: "Pulso" });
  return ContentService.createTextOutput("sent");
}
