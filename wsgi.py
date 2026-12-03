"""Entry point for gunicorn / Azure App Service:  gunicorn wsgi:app"""
from lockin import create_app

app = create_app()

if __name__ == "__main__":
    app.run(debug=False)
