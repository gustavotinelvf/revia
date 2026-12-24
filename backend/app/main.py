from fastapi import FastAPI

app = FastAPI(
    title="ReVia API",
    description="Intelligent Vehicle Routing and Optimization",
    version="0.1.0",
)


@app.get("/")
def root():
    return {
        "message": "Welcome to ReVia API",
        "status": "running",
    }


@app.get("/health")
def health_check():
    return {"status": "healthy"}