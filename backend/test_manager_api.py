from app import create_app
from flask_jwt_extended import create_access_token
from datetime import timedelta

app = create_app()

def test_login_and_create_department():
    with app.app_context():
        with app.test_client() as client:
            print("\n--- Testing LOGIN ---")
            # Try to log in with a test manager account
            login_response = client.post(
                "/auth/login",
                json={
                    "email": "prathmesh@gmail.com",
                    "password": "manager123"
                }
            )

            print("Login status:", login_response.status_code)
            print("Login response:", login_response.json)

            if login_response.status_code != 200:
                print("\n⚠️  Login failed — maybe user doesn’t exist.")
                print("Creating a temporary manager account for testing...\n")

                # Register a manager account (adjust role key if needed)
                register_response = client.post(
                    "/auth/register",
                    json={
                        "full_name": "Test Manager",
                        "username": "manager1",
                        "email": "manager@example.com",
                        "password": "manager123",
                        "role": "Manager"
                    }
                )

                print("Register status:", register_response.status_code)
                print("Register response:", register_response.json)

                # Try login again
                login_response = client.post(
                    "/auth/login",
                    json={
                        "username": "manager1",
                        "password": "manager123"
                    }
                )
                print("\nRetesting login...")
                print("Login status:", login_response.status_code)
                print("Login response:", login_response.json)

            data = login_response.json
            access_token = data.get("access_token") if data else None

            if not access_token:
                print("\n❌ Still no token, skipping department test.")
                return

            
if __name__ == "__main__":
    test_login_and_create_department()
