# In main.py or app.py (at the bottom)
from waitress import serve
from pulseChecker import create_app  # or just `app` if not using factory

app = create_app()  # or app = Flask(__name__)

if __name__ == "__main__":
    serve(
        app,
        host="0.0.0.0",
        port=58220,
        threads=4,          # Handle concurrent requests
        connection_limit=100,  # Max simultaneous connections
        channel_timeout=30     # Request timeout in seconds
    )