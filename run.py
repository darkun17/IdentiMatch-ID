import warnings
import uvicorn
from app.config import settings

warnings.filterwarnings('ignore', message=r'SymbolDatabase\.GetPrototype\(\) is deprecated')

if __name__ == '__main__':
    uvicorn.run(
        'app.main:app',
        host=settings.host,
        port=settings.port,
        access_log=False,
        log_level='warning',
        timeout_keep_alive=75,
        proxy_headers=True,
        forwarded_allow_ips='*',
    )
