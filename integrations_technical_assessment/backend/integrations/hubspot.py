# hubspot.py

import datetime
import json
import secrets
from fastapi import Request, HTTPException
from fastapi.responses import HTMLResponse
import httpx
import asyncio
import base64
import hashlib

import requests
from integrations.integration_item import IntegrationItem

from redis_client import add_key_value_redis, get_value_redis, delete_key_redis

# HubSpot OAuth Configuration
CLIENT_ID = 'your_hubspot_client_id'
CLIENT_SECRET = 'your_hubspot_client_secret'
REDIRECT_URI = 'http://localhost:8000/integrations/hubspot/oauth2callback'
SCOPES = 'contacts content'  # Basic scopes for contacts and content

authorization_url = f'https://app.hubspot.com/oauth/authorize?client_id={CLIENT_ID}&response_type=code&redirect_uri=http%3A%2F%2Flocalhost%3A8000%2Fintegrations%2Fhubspot%2Foauth2callback'

async def authorize_hubspot(user_id, org_id):
    state_data = {
        'state': secrets.token_urlsafe(32),
        'user_id': user_id,
        'org_id': org_id
    }
    encoded_state = base64.urlsafe_b64encode(json.dumps(state_data).encode('utf-8')).decode('utf-8')
    
    auth_url = f'{authorization_url}&state={encoded_state}&scope={SCOPES}'
    await add_key_value_redis(f'hubspot_state:{org_id}:{user_id}', json.dumps(state_data), expire=600)
    
    return auth_url

async def oauth2callback_hubspot(request: Request):
    if request.query_params.get('error'):
        raise HTTPException(status_code=400, detail=request.query_params.get('error'))
    
    code = request.query_params.get('code')
    encoded_state = request.query_params.get('state')
    
    if not code or not encoded_state:
        raise HTTPException(status_code=400, detail='Missing code or state parameter')
    
    try:
        state_data = json.loads(base64.urlsafe_b64decode(encoded_state.encode('utf-8')).decode('utf-8'))
    except Exception:
        raise HTTPException(status_code=400, detail='Invalid state parameter')
    
    original_state = state_data.get('state')
    user_id = state_data.get('user_id')
    org_id = state_data.get('org_id')
    
    saved_state = await get_value_redis(f'hubspot_state:{org_id}:{user_id}')
    
    if not saved_state or original_state != json.loads(saved_state).get('state'):
        raise HTTPException(status_code=400, detail='State does not match.')
    
    # Exchange code for access token
    token_url = 'https://api.hubapi.com/oauth/v1/token'
    token_data = {
        'grant_type': 'authorization_code',
        'client_id': CLIENT_ID,
        'client_secret': CLIENT_SECRET,
        'redirect_uri': REDIRECT_URI,
        'code': code
    }
    
    async with httpx.AsyncClient() as client:
        response, _ = await asyncio.gather(
            client.post(token_url, data=token_data),
            delete_key_redis(f'hubspot_state:{org_id}:{user_id}')
        )
        
        if response.status_code != 200:
            raise HTTPException(status_code=400, detail='Failed to exchange code for token')
        
        token_response = response.json()
        
        # Store credentials in Redis
        credentials = {
            'access_token': token_response.get('access_token'),
            'refresh_token': token_response.get('refresh_token'),
            'expires_in': token_response.get('expires_in'),
            'token_type': token_response.get('token_type', 'Bearer'),
            'hub_domain': token_response.get('hub_domain'),
            'hub_id': token_response.get('hub_id')
        }
        
        await add_key_value_redis(f'hubspot_credentials:{org_id}:{user_id}', json.dumps(credentials), expire=3600)
    
    return HTMLResponse('<script>window.close();</script>')

async def get_hubspot_credentials(user_id, org_id):
    credentials = await get_value_redis(f'hubspot_credentials:{org_id}:{user_id}')
    if credentials:
        return json.loads(credentials)
    return None

def create_integration_item_metadata_object(response_json: dict, item_type: str = None):
    """Create an IntegrationItem from HubSpot API response"""
    item_id = response_json.get('id')
    name = response_json.get('properties', {}).get('name') or response_json.get('properties', {}).get('firstname') or response_json.get('properties', {}).get('subject') or f"Item {item_id}"
    
    # Parse creation and modification times
    created_at = response_json.get('createdAt') or response_json.get('properties', {}).get('createdate')
    updated_at = response_json.get('updatedAt') or response_json.get('properties', {}).get('lastmodifieddate')
    
    creation_time = None
    last_modified_time = None
    
    if created_at:
        try:
            creation_time = datetime.datetime.fromisoformat(created_at.replace('Z', '+00:00'))
        except:
            pass
    
    if updated_at:
        try:
            last_modified_time = datetime.datetime.fromisoformat(updated_at.replace('Z', '+00:00'))
        except:
            pass
    
    # Generate URL if possible
    url = None
    if item_type == 'contact' and item_id:
        url = f"https://app.hubspot.com/contacts/{response_json.get('portalId', '')}/contact/{item_id}"
    elif item_type == 'company' and item_id:
        url = f"https://app.hubspot.com/contacts/{response_json.get('portalId', '')}/company/{item_id}"
    elif item_type == 'deal' and item_id:
        url = f"https://app.hubspot.com/contacts/{response_json.get('portalId', '')}/deal/{item_id}"
    
    return IntegrationItem(
        id=str(item_id) if item_id else None,
        type=item_type or 'hubspot_item',
        name=name,
        creation_time=creation_time,
        last_modified_time=last_modified_time,
        url=url,
        directory=False,
        visibility=True
    )

async def get_items_hubspot(credentials):
    """Fetch items from HubSpot using the provided credentials"""
    if isinstance(credentials, str):
        credentials = json.loads(credentials)
    
    access_token = credentials.get('access_token')
    if not access_token:
        raise HTTPException(status_code=400, detail='No access token found in credentials')
    
    headers = {
        'Authorization': f'Bearer {access_token}',
        'Content-Type': 'application/json'
    }
    
    integration_items = []
    
    async with httpx.AsyncClient() as client:
        # Fetch contacts
        try:
            contacts_response = await client.get(
                'https://api.hubapi.com/crm/v3/objects/contacts',
                headers=headers,
                params={'limit': 10, 'properties': 'firstname,lastname,email,createdate,lastmodifieddate'}
            )
            
            if contacts_response.status_code == 200:
                contacts_data = contacts_response.json()
                for contact in contacts_data.get('results', []):
                    item = create_integration_item_metadata_object(contact, 'contact')
                    integration_items.append(item)
        except Exception as e:
            print(f"Error fetching contacts: {e}")
        
        # Fetch companies
        try:
            companies_response = await client.get(
                'https://api.hubapi.com/crm/v3/objects/companies',
                headers=headers,
                params={'limit': 10, 'properties': 'name,domain,createdate,lastmodifieddate'}
            )
            
            if companies_response.status_code == 200:
                companies_data = companies_response.json()
                for company in companies_data.get('results', []):
                    item = create_integration_item_metadata_object(company, 'company')
                    integration_items.append(item)
        except Exception as e:
            print(f"Error fetching companies: {e}")
        
        # Fetch deals
        try:
            deals_response = await client.get(
                'https://api.hubapi.com/crm/v3/objects/deals',
                headers=headers,
                params={'limit': 10, 'properties': 'dealname,amount,createdate,lastmodifieddate'}
            )
            
            if deals_response.status_code == 200:
                deals_data = deals_response.json()
                for deal in deals_data.get('results', []):
                    item = create_integration_item_metadata_object(deal, 'deal')
                    integration_items.append(item)
        except Exception as e:
            print(f"Error fetching deals: {e}")
    
    print(f"Retrieved {len(integration_items)} HubSpot items:")
    for item in integration_items:
        print(f"- {item.type}: {item.name} (ID: {item.id})")
    
    return integration_items