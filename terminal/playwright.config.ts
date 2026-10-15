import { defineConfig } from '@playwright/test';
export default defineConfig({
 testDir:'./browser-tests',workers:1,timeout:60000,
 use:{baseURL:'http://127.0.0.1:3000',screenshot:'only-on-failure',trace:'retain-on-failure'},
 reporter:[['list'],['html',{open:'never'}]],
 webServer:[
  {command:'python -m uvicorn services.api.app:app --host 127.0.0.1 --port 8000',cwd:'..',url:'http://127.0.0.1:8000/api/v1/health',timeout:60000,reuseExistingServer:false,env:{DASHBOARD_PROVIDER_STATE_DIR:'data/runtime/axis1-browser-empty'}},
  {command:'npm run start',url:'http://127.0.0.1:3000',timeout:60000,reuseExistingServer:false},
 ],
});
