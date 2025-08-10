// hubspot.js

import { useState, useEffect } from 'react';
import {
    Box,
    Button,
    CircularProgress
} from '@mui/material';
import axios from 'axios';

export const HubSpotIntegration = ({ user, org, integrationParams, setIntegrationParams }) => {
    const [isConnected, setIsConnected] = useState(false);
    const [isConnecting, setIsConnecting] = useState(false);

    // Function to open OAuth in a new window
    const handleConnectClick = async () => {
        try {
            setIsConnecting(true);
            const formData = new FormData();
            formData.append('user_id', user);
            formData.append('org_id', org);
            const response = await axios.post(`http://localhost:8000/integrations/hubspot/authorize`, formData);
            const authURL = response?.data;

            const newWindow = window.open(authURL, 'HubSpot Authorization', 'width=600, height=600');

            // Polling for the window to close
            const pollTimer = window.setInterval(() => {
                if (newWindow?.closed !== false) { 
                    window.clearInterval(pollTimer);
                    handleWindowClosed();
                }
            }, 200);
        } catch (e) {
            setIsConnecting(false);
            alert(e?.response?.data?.detail);
        }
    }

    // Function to handle logic when the OAuth window closes
    const handleWindowClosed = async () => {
        try {
            const formData = new FormData();
            formData.append('user_id', user);
            formData.append('org_id', org);
            const response = await axios.post(`http://localhost:8000/integrations/hubspot/credentials`, formData);
            const credentials = response.data; 
            if (credentials) {
                setIsConnecting(false);
                setIsConnected(true);
                setIntegrationParams({
                    ...integrationParams,
                    credentials: JSON.stringify(credentials)
                });
            } else {
                setIsConnecting(false);
                alert('Failed to retrieve HubSpot credentials. Please try again.');
            }
        } catch (e) {
            setIsConnecting(false);
            alert('Failed to retrieve HubSpot credentials. Please try again.');
        }
    }

    // Function to load HubSpot data
    const handleLoadDataClick = async () => {
        try {
            const formData = new FormData();
            formData.append('credentials', integrationParams.credentials);
            const response = await axios.post(`http://localhost:8000/integrations/hubspot/load`, formData);
            console.log('HubSpot data loaded:', response.data);
            alert(`Successfully loaded ${response.data.length} HubSpot items. Check console for details.`);
        } catch (e) {
            console.error('Error loading HubSpot data:', e);
            alert('Failed to load HubSpot data. Please check console for details.');
        }
    }

    return (
        <Box display='flex' justifyContent='center' alignItems='center' flexDirection='column' sx={{ mt: 2 }}>
            <Box display='flex' flexDirection='column' alignItems='center'>
                {!isConnected ? (
                    <Button 
                        variant="contained" 
                        onClick={handleConnectClick} 
                        disabled={isConnecting}
                        sx={{ mt: 2 }}
                    >
                        {isConnecting ? (
                            <>
                                <CircularProgress size={20} sx={{ mr: 1 }} />
                                Connecting to HubSpot...
                            </>
                        ) : (
                            'Connect to HubSpot'
                        )}
                    </Button>
                ) : (
                    <Box display='flex' flexDirection='column' alignItems='center'>
                        <Button 
                            variant="contained" 
                            color="success" 
                            disabled
                            sx={{ mt: 2 }}
                        >
                            ✓ Connected to HubSpot
                        </Button>
                        <Button 
                            variant="outlined" 
                            onClick={handleLoadDataClick}
                            sx={{ mt: 2 }}
                        >
                            Load HubSpot Data
                        </Button>
                    </Box>
                )}
            </Box>
        </Box>
    );
};
