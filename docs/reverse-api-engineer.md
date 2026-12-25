# Reverse API Engineer integration guide

Reverse API Engineer (RAE) is a developer-side capture/code-generation tool. It is **not** a hotel inventory provider and is not a runtime dependency of the Hotel Agent.

## Why the target website is required

RAE captures the network requests made by one specific website and generates a typed client for those endpoints. A working integration therefore requires:
- one selected hotel website/domain;
- permission to access and automate that website;
- a representative search flow (destination, dates, guests, rooms);
- a generated client whose returned fields can be mapped to the Hotel Agent's evidence model.

Do not guess a site's private endpoints or reuse another site's generated client.

## Install on Windows

Use 64-bit Windows and Python 3.11+ (the RAE project currently documents Python 3.11+). Install the standalone CLI outside this app's requirements.txt:

~~~powershell
uv tool install reverse-api-engineer
reverse-api-engineer --version
~~~

Agent mode also needs Node.js 20.19+ and a configured supported coding-agent provider. Manual mode can be installed with:

~~~powershell
uv tool install "reverse-api-engineer[manual]"
playwright install chromium
~~~

If the CLI is not installed, confirm before installing it. For an authenticated site, use manual capture in your own browser; never share cookies, tokens, or HAR contents.

## Capture a site-specific client

After selecting the authorized website, capture its real hotel-search flow:

~~~powershell
reverse-api-engineer agent --prompt "Capture the hotel search request and generate a Python client. Inputs: destination, check-in, check-out, guests, rooms. Return hotel name, location, displayed price and currency, rating and review count, image URL, and source URL. Preserve pagination and clearly identify fields the site does not return." --url "https://YOUR-AUTHORIZED-HOTEL-SITE.example" --json
~~~

The URL above is a placeholder, not a working hotel provider. Review the generated Python client and README before running it. Verify that it returns actual hotel records, not just an HTTP 200 response.

## Connect the generated client

The Hotel Agent accepts a search function through HotelAgent(search_fn=...). Adapt the generated client's arguments and response shape in a small Python wrapper, then inject that wrapper. Keep the original source URL and page evidence available: downstream verification must reject unsupported prices, ratings, addresses, and other claims.

Do not add generated client code to the app until its endpoint behavior and data mapping are tested. Keep captured HAR files, browser profiles, cookies, bearer tokens, CSRF tokens, and other credentials out of Git.

## Current status

The app still uses Tavily for generic discovery. No site-specific RAE client has been generated or connected yet because no hotel website has been selected. RAE's supported model/provider setup must also be checked separately; do not assume the FreeModel endpoint is supported by RAE.
