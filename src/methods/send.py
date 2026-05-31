import base64
from email.message import EmailMessage


def create_and_send_message(service):
    message = EmailMessage()
    message.set_content("Hi there! This is a test email sent from the Google Mail API.")
    message["To"] = "recipient@example.com"
    message["From"] = "sender@example.com"
    message["Subject"] = "Test Email from API"

    # Encode the message as Base64Url
    encoded_message = base64.urlsafe_b64encode(message.as_bytes()).decode()

    create_message = {"raw": encoded_message}

    try:
        # Call the Gmail API's users.messages.send method
        send_message = service.users().messages().send(userId="me", body=create_message).execute()
        print(f"Message Id: {send_message['id']}")
        return send_message
    except Exception as e:
        print(f"An error occurred: {e}")
        return None


# Assuming 'service' is your authenticated API client object
# create_and_send_message(service)
