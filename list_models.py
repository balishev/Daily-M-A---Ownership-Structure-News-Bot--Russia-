#!/usr/bin/env python3
import os
import aiohttp
import asyncio
import uuid
import json
from dotenv import load_dotenv

load_dotenv()

async def main():
    auth_key = os.getenv('GIGACHAT_AUTH_KEY')
    scope = os.getenv('GIGACHAT_SCOPE', 'GIGACHAT_API_PERS')
    oauth_url = os.getenv('GIGACHAT_OAUTH_URL', 'https://ngw.devices.sberbank.ru:9443/api/v2/oauth')
    verify_ssl = os.getenv('GIGACHAT_VERIFY_SSL', 'False').lower() == 'true'
    
    # Получить токен
    headers = {
        'Authorization': f'Basic {auth_key}',
        'Content-Type': 'application/x-www-form-urlencoded',
        'Accept': 'application/json',
        'RqUID': str(uuid.uuid4()),
    }
    data = {'scope': scope}
    timeout = aiohttp.ClientTimeout(total=30)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        try:
            async with session.post(oauth_url, data=data, headers=headers, ssl=verify_ssl) as resp:
                if resp.status != 200:
                    print(f'Token error: {resp.status}', await resp.text())
                    return
                token_data = await resp.json()
                token = token_data.get('access_token')
                if not token:
                    print('No token in response:', token_data)
                    return
                print('Token obtained')
                # Запрос моделей
                api_base = 'https://gigachat.devices.sberbank.ru'
                models_url = f'{api_base}/api/v1/models'
                headers = {'Authorization': f'Bearer {token}', 'Accept': 'application/json'}
                async with session.get(models_url, headers=headers, ssl=verify_ssl) as resp2:
                    if resp2.status != 200:
                        print(f'Models error: {resp2.status}', await resp2.text())
                        return
                    models_data = await resp2.json()
                    print('Available models:')
                    for m in models_data.get('data', []):
                        print(f'  - ID: {m.get("id")}, Object: {m.get("object")}, Owner: {m.get("owned_by", "unknown")}')
        except Exception as e:
            print('Exception:', e)

if __name__ == '__main__':
    asyncio.run(main())