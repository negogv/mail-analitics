from fastapi import FastAPI
from fastapi.responses import JSONResponse

from src.api.emails import emailsRouter
from src.api.routers import updateRouter, authRouter


app = FastAPI(
    title="Gmail-Manal API",
    description="Gmail-Manal (abbr. Gmail Mail analytics) is an API to create analytics from your Gmail",
)

app.include_router(updateRouter)
app.include_router(authRouter)
app.include_router(emailsRouter)


@app.get("/", response_class=JSONResponse)
async def root():
    return JSONResponse(
        {
            "message": "You're got connection! Sign up on <this endpoint>, get your username, \
log in to google with your email and send them with each request in headers with X-Username and X-Email headers"
        }
    )
