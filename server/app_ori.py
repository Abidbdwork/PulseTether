from flask import Flask, render_template, jsonify
from database import MongoRepository
from config import CONFIG

app = Flask(__name__)
repo = MongoRepository()


@app.route("/")
def dashboard():
    """Main dashboard: Last build report for each script."""
    latest_runs = repo.get_latest_runs()
    return render_template("index.html", runs=latest_runs, refresh=CONFIG.AUTO_REFRESH)


@app.route("/script/<script_name>")
def script_detail(script_name):
    """Script detail page: Full run history."""
    runs = list(repo.db.runs.find({"script_name": script_name}).sort("start_time", -1))
    return render_template("detail.html", script_name=script_name, runs=runs)


@app.route("/health")
def health_check():
    """Health check endpoint for orchestrators (K8s/Docker)."""
    try:
        repo.client.admin.command('ping')
        return jsonify({"status": "healthy", "database": "connected"}), 200
    except Exception as e:
        return jsonify({"status": "unhealthy", "error": str(e)}), 500


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
