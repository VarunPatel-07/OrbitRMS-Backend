import json
import os
import time
import unicodedata
from urllib.parse import quote

import httpx
import requests
from dotenv import load_dotenv
from fastapi import APIRouter, HTTPException, Query, Request, status

from config.EnvConfig import EnvConfig
from constants.constant import SUCCESS
from database.CacheDatabase import cache_database
from middleware.RateLimiting import limiter
from utils.helper.formateDateOnTheBaseOfTheCountry import (
    formateDateOnTheBaseOfTheCountry,
)
from utils.responseMessages import ERROR_MESSAGE, SUCCESS_MESSAGE

load_dotenv(override=True)

API_RATE_LIMITING = EnvConfig.API_RATE_LIMITING
GEONAME_API_USERNAME = EnvConfig.GEONAME_API_USERNAME
REST_API_URL = EnvConfig.REST_API_URL
REST_API_URL_SECRET_KEY = EnvConfig.REST_API_URL_SECRET_KEY


async def fetch_data(url, retries=3, timeout=20, headers=None):
    async with httpx.AsyncClient() as client:
        for attempt in range(retries):
            try:
                response = await client.get(url, timeout=timeout, headers=headers)
                response.raise_for_status()
                return response.json()
            except (httpx.RequestError, httpx.TimeoutException) as e:
                if attempt < retries - 1:
                    time.sleep(2)
                    continue

                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail={
                        "message": ERROR_MESSAGE.ERROR_FETCHING_DATA,
                        "success": SUCCESS.FALSE,
                        "error": str(e),
                    },
                )


countryApiRouter = APIRouter(prefix="/app/v1/country-info", tags=["country"])


@countryApiRouter.get("/fetchAll", status_code=status.HTTP_200_OK)
@limiter.limit(API_RATE_LIMITING)
async def FetchAllTheCountry(request: Request, order: str = Query("asc", alias="order")):
    try:
        cache_data_key = "AllCountryDataInfo"

        cached_data = await cache_database.get(cache_data_key)

        if cached_data:
            cached_Data = json.loads(cached_data)
            cached_sorted_data = sorted(cached_Data, key=lambda x: x["country_name"], reverse=(order.lower() == "desc"))
            return {
                "message": SUCCESS_MESSAGE.COUNTRY_INFO_FETCHED_SUCCESSFULLY,
                "success": SUCCESS.TRUE,
                "data": cached_sorted_data,
            }

        countries = []
        offset = 0

        while True:
            response = requests.get(
                REST_API_URL,
                params={"offset": offset},
                headers={"Authorization": f"Bearer {REST_API_URL_SECRET_KEY}"},
                timeout=20,
            )

            response.raise_for_status()

            page = response.json()["data"]
            countries.extend(page["objects"])

            if not page["meta"]["more"]:
                break
            offset += page["meta"]["limit"]

        countryArray = []

        for country in countries:
            country_code = country["codes"]["alpha_2"]

            if not country_code:
                continue

            calling_codes = country.get("calling_codes") or []

            countryArray.append(
                {
                    "country_name": country["names"]["common"],
                    "country_flag": country["flag"]["emoji"],
                    "country_code": country_code,
                    "country_number_code": f"+{calling_codes[0]}" if calling_codes else "",
                }
            )

        sortedData = sorted(countryArray, key=lambda x: x["country_name"], reverse=(order.lower() == "desc"))

        await cache_database.set(cache_data_key, json.dumps(sortedData), ex=30 * 24 * 3600)

        return {
            "message": SUCCESS_MESSAGE.COUNTRY_INFO_FETCHED_SUCCESSFULLY,
            "success": SUCCESS.TRUE,
            "data": sortedData,
        }

    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "message": ERROR_MESSAGE.ERROR_WHILE_FETCHING_COUNTRY,
                "success": SUCCESS.FALSE,
                "error": str(e),
            },
        )


@countryApiRouter.get("/getCountryInfo", status_code=status.HTTP_200_OK)
@limiter.limit(API_RATE_LIMITING)
async def GetCountryInfo(
    request: Request,
    country: str = Query(..., alias="country"),
    order: str = Query("asc", alias="order"),
):

    try:
        cache_data_key = f"CountryDataFor-{country}"

        cached_data = await cache_database.get(cache_data_key)

        if cached_data:
            cached_statesData = json.loads(cached_data)
            cached_reverse = order.lower() == "desc"
            cached_statesData.sort(key=lambda x: x["state_name"], reverse=cached_reverse)
            return {
                "message": SUCCESS_MESSAGE.COUNTRY_INFO_FETCHED_SUCCESSFULLY,
                "success": SUCCESS.TRUE,
                "data": {
                    "country": country,
                    "states": cached_statesData,
                },
            }

        username = GEONAME_API_USERNAME

        country_url = f"http://api.geonames.org/searchJSON?country={country}&featureCode=ADM1&username={username}"

        states_data = await fetch_data(country_url)

        if "geonames" not in states_data or not states_data["geonames"]:
            new_country_url = f"http://api.geonames.org/searchJSON?country={country}&username={username}"
            states_data = await fetch_data(new_country_url)

            if "geonames" not in states_data or not states_data["geonames"]:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail={"message": ERROR_MESSAGE.NO_STATE_FOUND, "success": SUCCESS.FALSE},
                )

        states = states_data["geonames"]

        state_array = []
        for state in states:
            state_name = state["name"]
            state_code = state.get("adminCode1", "")

            formatted_state_name = ""

            if any(ord(char) > 127 for char in state_name):
                formatted_state_name = (
                    unicodedata.normalize("NFD", state_name).encode("ascii", "ignore").decode("utf-8").lower()
                )
            else:
                formatted_state_name = state_name.lower()

            state_array.append({"state_name": formatted_state_name, "state_code": state_code})

        reverse = order.lower() == "desc"
        state_array.sort(key=lambda x: x["state_name"], reverse=reverse)
        await cache_database.set(cache_data_key, json.dumps(state_array), ex=30 * 24 * 3600)

        return {
            "message": SUCCESS_MESSAGE.COUNTRY_INFO_FETCHED_SUCCESSFULLY,
            "success": SUCCESS.TRUE,
            "data": {
                "country": country,
                "states": state_array,
            },
        }
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "message": ERROR_MESSAGE.ERROR_WHILE_FETCHING_COUNTRY,
                "success": SUCCESS.FALSE,
                "error": str(e),
            },
        )


@countryApiRouter.get("/getStateInfo", status_code=status.HTTP_200_OK)
@limiter.limit(API_RATE_LIMITING)
async def GetStateInfo(
    request: Request,
    country: str = Query(..., alias="country"),
    state_code: str = Query(..., alias="state_code"),
    order: str = Query("asc", alias="order"),
):
    try:
        cached_data_key = f"cached_{state_code}_for_{country}"
        cached_data = await cache_database.get(cached_data_key)
        if cached_data:
            formatted_cached_data = json.loads(cached_data)
            cached_reverse = order.lower() == "desc"
            sorted_cached_data = sorted(formatted_cached_data, reverse=cached_reverse)
            return {
                "message": SUCCESS_MESSAGE.FETCHED_SUCCESSFULLY,
                "success": SUCCESS.TRUE,
                "data": {
                    "country": country,
                    "states": state_code,
                    "cities_array": sorted_cached_data,
                },
            }

        username = GEONAME_API_USERNAME
        cities_url = f"http://api.geonames.org/searchJSON?adminCode1={state_code}&country={country}&featureClass=P&username={username}"

        cities_data = await fetch_data(cities_url)

        if "geonames" not in cities_data or not cities_data["geonames"]:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"message": ERROR_MESSAGE.NO_CITY_FOUND, "success": SUCCESS.FALSE},
            )
        cities = cities_data["geonames"]

        cities_array = []
        for city in cities:
            city_name = city["name"]
            formatted_city_name = ""

            if any(ord(char) > 127 for char in city_name):
                formatted_city_name = (
                    unicodedata.normalize("NFD", city_name).encode("ascii", "ignore").decode("utf-8").lower()
                )
            else:
                formatted_city_name = city_name.lower()
            cities_array.append(formatted_city_name)
        reverse = order.lower() == "desc"
        sorted_data = sorted(cities_array, reverse=reverse)
        await cache_database.set(cached_data_key, json.dumps(cities_array), ex=30 * 24 * 3600)
        return {
            "message": SUCCESS_MESSAGE.FETCHED_SUCCESSFULLY,
            "success": SUCCESS.TRUE,
            "data": {
                "country": country,
                "states": state_code,
                "cities_array": sorted_data,
            },
        }

    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "message": ERROR_MESSAGE.ERROR_WHILE_FETCHING_STATE_DATA,
                "success": SUCCESS.FALSE,
                "error": str(e),
            },
        )


@countryApiRouter.get("/getFormats", status_code=status.HTTP_200_OK)
@limiter.limit(API_RATE_LIMITING)
async def getCountryFormats(request: Request, country_code: str = Query(..., alias="country-code")):
    try:
        cached_data_key = f"{country_code}_date_formate"
        cached_data = await cache_database.get(cached_data_key)
        if cached_data:
            formatted_cached_data = json.loads(cached_data)
            return {
                "message": SUCCESS_MESSAGE.FETCHED_SUCCESSFULLY,
                "success": SUCCESS.TRUE,
                "data": {
                    "postal_code_formate": formatted_cached_data.get("postal_code_formate"),
                    "timeZones": formatted_cached_data.get("timeZones"),
                    "country_date_formate": formatted_cached_data.get("country_date_formate"),
                },
            }
        base_url = REST_API_URL.split("?")[0]
        response = await fetch_data(
            url=f"{base_url}/codes.alpha_2/{quote(country_code, safe='')}",
            headers={"Authorization": f"Bearer {REST_API_URL_SECRET_KEY}"},
        )

        countries = response["data"]["objects"]

        # An unknown country code returns 200 with an empty list
        if not countries:
            raise ValueError("country Not Found")

        resData = countries[0]

        timeZones = resData.get("timezones")
        country_code = resData["codes"]["alpha_2"]
        postalCode = resData.get("postal_code") or {}

        # Countries without postal codes return an empty format
        if not postalCode.get("format"):
            postalCode = None

        country_date_formate = await formateDateOnTheBaseOfTheCountry(country_code)

        data = {
            "postal_code_formate": postalCode,
            "timeZones": timeZones,
            "country_date_formate": (
                country_date_formate.get("dateFormat")
                if country_date_formate.get("success")
                else country_date_formate.get("error")
            ),
        }

        await cache_database.set(cached_data_key, json.dumps(data), ex=30 * 24 * 3600)

        return {
            "message": SUCCESS_MESSAGE.FETCHED_SUCCESSFULLY,
            "success": SUCCESS.TRUE,
            "data": {
                "postal_code_formate": postalCode,
                "timeZones": timeZones,
                "country_date_formate": (
                    country_date_formate.get("dateFormat")
                    if country_date_formate.get("success")
                    else country_date_formate.get("error")
                ),
            },
        }

    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "message": ERROR_MESSAGE.ERROR_WHILE_FETCHING_STATE_DATA,
                "success": SUCCESS.FALSE,
                "error": str(e),
            },
        )
