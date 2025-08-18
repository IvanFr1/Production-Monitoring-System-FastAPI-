from fastapi import FastAPI

app = FastAPI(title='Production Overview')

@app.get('/')
async def read_root():
    return 'Hello World'