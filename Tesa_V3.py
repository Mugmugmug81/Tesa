import os
import logging
import datetime
from datetime import timedelta
import time
import re
import json
import requests
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import (
    TimeoutException,
    NoSuchElementException,
    ElementClickInterceptedException,
    StaleElementReferenceException
)
from webdriver_manager.chrome import ChromeDriverManager

# --- Configuration ---
class Config:
    # Set to False to see the browser, True to run in the background
    HEADLESS_MODE = False
    
    # URL to start the search on (main Groupon homepage)
    BASE_URL = "https://www.groupon.com/"
    
    # Xpath for Continue to Checkout page
    DEAL_PAGE_CHECKOUT_BUTTON = "//div[text()='Continue to checkout']"

    # Timeouts for Selenium waits
    SELENIUM_TIMEOUT_SECONDS = 30
    SELENIUM_ELEMENT_CLICK_TIMEOUT_SECONDS = 10
    
    # User-defined search criteria
    # We will replace SEARCH_CITY with a list of cities to choose from
    SEARCH_CITIES = [
        "New York", "Los Angeles", "Chicago", "Houston", "Phoenix",
        "Philadelphia", "San Antonio", "San Diego", "Dallas", "San Jose",
        "Austin", "Jacksonville", "Fort Worth", "Columbus", "Charlotte"
    ]
    # How many random cities to choose from the list above
    NUM_CITIES_TO_SEARCH = 3 # You can change this to 10
    
    # Date offsets for dynamic date selection (CURRENT_DATE + X days)
    CHECK_IN_DAYS_FROM_NOW = 3
    CHECK_OUT_DAYS_FROM_NOW = 5
    
    # --- IMPORTANT: SELENIUM SELECTORS ---
    # These selectors may change. If the script fails, these are the first things to re-inspect.
    
    # Main search input field on the homepage
    HOME_PAGE_SEARCH_INPUT = "input[name='query']"
    
    # First search result card for a travel deal
    # UPDATED to a more robust CSS Selector that "starts with" the prefix
    FIRST_TRAVEL_DEAL_CARD = "a[data-testid^='deal-card-']"

    # Calendar input field on the deal page
    DEAL_PAGE_CALENDAR_INPUT = "button[data-testid='date-check-in-button']"
    
    # Next month button in the calendar pop-up
    # UPDATED with a reliable data-testid selector
    CALENDAR_NEXT_MONTH_BUTTON = "button[data-testid='calendar-next-month']"

    # Selector for the displayed month/year title in the calendar pop-up
    CALENDAR_HEADER_MONTH_YEAR_SELECTOR = "h2[data-testid='current-month']"
    
    # --- Logging ---
    LOG_FILE_NAME = "groupon_automation.log"
    LOG_LEVEL = logging.INFO
    
# --- Setup Logging ---
def setup_logging():
    if os.path.exists(Config.LOG_FILE_NAME):
        os.remove(Config.LOG_FILE_NAME)
    
    logging.basicConfig(
        level=Config.LOG_LEVEL,
        format='%(asctime)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler(Config.LOG_FILE_NAME),
            logging.StreamHandler()
        ]
    )

# --- Helper Functions ---
def _accept_cookies(driver):
    """Handles cookie consent pop-ups if they appear."""
    try:
        logging.info("Checking for cookie consent pop-up...")
        accept_button = WebDriverWait(driver, 15).until(
            EC.element_to_be_clickable((By.XPATH, "//button[contains(., 'Accept') or contains(., 'Agree')]"))
        )
        if accept_button:
            logging.info("Cookie consent pop-up found. Clicking 'Accept'.")
            driver.execute_script("arguments[0].click();", accept_button)
            time.sleep(2)
    except TimeoutException:
        logging.info("No cookie consent pop-up found or it didn't appear in time. Proceeding.")
    except Exception as e:
        logging.error(f"An error occurred while trying to handle the cookie pop-up: {e}")

def _select_date_in_calendar(driver: webdriver.Chrome, target_date_obj: datetime.date, is_check_in: bool):
    """
    Navigates calendar to target_date_obj and clicks it.
    Assumes calendar pop-up is already open.
    """
    target_year = target_date_obj.year
    target_month = target_date_obj.month
    
    log_prefix = "check-in" if is_check_in else "check-out"
    logging.info(f"Attempting to select {log_prefix} date: {target_date_obj.strftime('%Y-%m-%d')}")

    max_month_navigation_attempts = 24 

    for attempt in range(max_month_navigation_attempts):
        try:
            calendar_header_element = WebDriverWait(driver, 5).until(
                EC.visibility_of_element_located((By.CSS_SELECTOR, Config.CALENDAR_HEADER_MONTH_YEAR_SELECTOR))
            )
            current_month_year_text = calendar_header_element.text.strip()
            
            current_calendar_display_date = datetime.datetime.strptime(current_month_year_text, "%b %Y").date()
            current_calendar_month = current_calendar_display_date.month
            current_calendar_year = current_calendar_display_date.year

            logging.info(f"Attempt {attempt+1}: Current calendar display: {current_month_year_text}")

            if current_calendar_year == target_year and current_calendar_month == target_month:
                logging.info(f"Target month/year {target_month}/{target_year} is visible. Clicking day {target_date_obj.day}.")
                
                day_selector = f"button[data-testid='calendar-day-{target_date_obj.strftime('%Y-%m-%d')}']"
                
                day_element = WebDriverWait(driver, Config.SELENIUM_ELEMENT_CLICK_TIMEOUT_SECONDS).until(
                    EC.element_to_be_clickable((By.CSS_SELECTOR, day_selector))
                )
                
                driver.execute_script("arguments[0].click();", day_element)
                logging.info(f"Successfully clicked {target_date_obj.strftime('%Y-%m-%d')}.")
                time.sleep(0.5) 
                return
            
            elif (current_calendar_year < target_year) or \
                 (current_calendar_year == target_year and current_calendar_month < target_month):
                
                logging.info(f"Current month is before target. Attempting to force-click 'Next Month'.")
                
                next_month_button = WebDriverWait(driver, Config.SELENIUM_ELEMENT_CLICK_TIMEOUT_SECONDS).until(
                    EC.presence_of_element_located((By.CSS_SELECTOR, Config.CALENDAR_NEXT_MONTH_BUTTON))
                )
                
                driver.execute_script("arguments[0].click();", next_month_button)
                logging.info("Clicked 'Next Month' button (via JS).")
                time.sleep(1.5) 
                
            else: 
                logging.warning(f"Calendar is displaying a month past the target date. This shouldn't happen.")
                break 
                
        except TimeoutException as e:
            logging.error(f"Timeout selecting {log_prefix} date {target_date_obj.strftime('%Y-%m-%d')}. Calendar header or navigation button not found.")
            raise Exception(f"Failed to select {log_prefix} date.")
        except NoSuchElementException as e:
            logging.error(f"Required calendar element not found for {target_date_obj.strftime('%Y-%m-%d')}.")
            raise Exception(f"Failed to select {log_prefix} date.")
        except ValueError as e:
            logging.error(f"Could not parse calendar header text '{current_month_year_text}'. Check CALENDAR_HEADER_MONTH_YEAR_SELECTOR and parsing format.")
            raise Exception(f"Failed to select {log_prefix} date.")
        except Exception as e:
            logging.error(f"An unexpected error occurred during date selection: {e}", exc_info=True)
            raise Exception(f"Failed to select {log_prefix} date.")

    logging.error(f"Failed to select {log_prefix} date {target_date_obj.strftime('%Y-%m-%d')} after {attempt + 1} attempts.")
    raise Exception(f"Failed to select {log_prefix} date.")

def search_and_extract_deals(driver: webdriver.Chrome, search_city: str):
    """
    New function to perform a search from the homepage and select a deal.
    """
    logging.info(f"Starting automation for search query: '{search_city} hotels'")
    
    try:
        driver.get(Config.BASE_URL)
        logging.info(f"Navigated to {Config.BASE_URL}")

        _accept_cookies(driver)
        
        search_input = WebDriverWait(driver, Config.SELENIUM_TIMEOUT_SECONDS).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, Config.HOME_PAGE_SEARCH_INPUT))
        )
        search_query = f"{search_city} hotels"
        search_input.send_keys(search_query)
        logging.info(f"Entered search query: '{search_query}'")
        
        search_input.send_keys(Keys.ENTER)
        logging.info("Pressed ENTER to initiate the search.")
        
        # --- UPDATED LOGIC ---
        # Waits a longer time for the first travel deal card to become clickable,
        # which allows the search results page to fully load.
        logging.info("Waiting for first travel deal to load and clicking it.")
        for i in range(3): # Attempt up to 3 times to click the element
            try:
                first_deal_card = WebDriverWait(driver, 7).until(
                    EC.element_to_be_clickable((By.CSS_SELECTOR, Config.FIRST_TRAVEL_DEAL_CARD))
                )
                # Using JavaScript to click can sometimes be more reliable
                driver.execute_script("arguments[0].click();", first_deal_card)
                logging.info(f"First deal card clicked successfully on attempt {i+1}.")
                break # Exit the loop if the click is successful
            except StaleElementReferenceException:
                logging.warning(f"Stale element reference on attempt {i+1}, retrying...")
                if i == 2:
                    raise # If it fails on the last attempt, re-raise the exception
            except Exception as e:
                logging.error(f"An error occurred while clicking the deal card: {e}")
                raise # Re-raise for other unexpected exceptions
        # --- END UPDATED LOGIC ---
        
        # Now on the deal page, wait for the calendar to be ready
        logging.info("Waiting for calendar input on deal page...")
        calendar_input = WebDriverWait(driver, Config.SELENIUM_TIMEOUT_SECONDS).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, Config.DEAL_PAGE_CALENDAR_INPUT))
        )
        driver.execute_script("arguments[0].click();", calendar_input)
        logging.info("Clicked the calendar input field to open the calendar.")
        
        time.sleep(2)
        
        today = datetime.date.today()
        check_in_date = today + timedelta(days=Config.CHECK_IN_DAYS_FROM_NOW)
        check_out_date = today + timedelta(days=Config.CHECK_OUT_DAYS_FROM_NOW)
        
        logging.info(f"Calculated check-in date: {check_in_date.strftime('%Y-%m-%d')}")
        logging.info(f"Calculated check-out date: {check_out_date.strftime('%Y-%m-%d')}")

        _select_date_in_calendar(driver, check_in_date, is_check_in=True)
        _select_date_in_calendar(driver, check_out_date, is_check_in=False)

        logging.info("Date selection complete. Proceeding...")
        return True
        
    except (TimeoutException, NoSuchElementException) as e:
        logging.error(f"Timeout or element not found during new search workflow.")
        logging.error(f"Error details: {e}")
        return False
    except Exception as e:
        logging.error(f"An unexpected error occurred: {e}", exc_info=True)
        return False

# --- Main Execution Block ---
if __name__ == '__main__':
    setup_logging()
    
    options = webdriver.ChromeOptions()
    if Config.HEADLESS_MODE:
        options.add_argument("--headless")
        
    service = Service(ChromeDriverManager().install())
    driver = None
    
    # NEW LOGIC: Select random cities
    import random
    random_cities = random.sample(Config.SEARCH_CITIES, k=Config.NUM_CITIES_TO_SEARCH)
    logging.info(f"Randomly selected cities for search: {random_cities}")

    try:
        driver = webdriver.Chrome(service=service, options=options)
        driver.maximize_window()
        driver.set_page_load_timeout(Config.SELENIUM_TIMEOUT_SECONDS)
        
        # Loop through each randomly selected city
        for city in random_cities:
            logging.info(f"--- STARTING AUTOMATION FOR CITY: {city} ---")
            if search_and_extract_deals(driver, city):
                logging.info(f"Script for {city} finished successfully.")
            else:
                logging.error(f"Script failed for {city}.")
            # Pause between searches to avoid being flagged as a bot
            time.sleep(5) 
            
    except Exception as e:
        logging.critical(f"A fatal error occurred during WebDriver setup or execution: {e}")
        
    finally:
        if driver:
            logging.info("Closing WebDriver.")
            driver.quit()