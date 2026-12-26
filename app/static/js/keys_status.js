// Interactive effects for statistics visualization

const DISPLAY_TIMEZONE_STORAGE_KEY = "gb_display_timezone";
const AUTO_REFRESH_ENABLED_STORAGE_KEY = "gb_auto_refresh_enabled";
const AUTO_REFRESH_INTERVAL_STORAGE_KEY = "gb_auto_refresh_interval";
const ALLOWED_AUTO_REFRESH_INTERVALS = [5, 15, 30, 45, 60, 90];
const FIXED_TIMEZONE_OFFSETS_MINUTES = {
  UTC: 0,
  "Asia/Shanghai": 480,
  "Asia/Hong_Kong": 480,
  "Asia/Taipei": 480,
  "Asia/Singapore": 480,
  "Asia/Tokyo": 540,
  "Asia/Seoul": 540,
};

function getStoredDisplayTimezone() {
  try {
    return localStorage.getItem(DISPLAY_TIMEZONE_STORAGE_KEY) || "auto";
  } catch (_) {
    return "auto";
  }
}

function setStoredDisplayTimezone(tz) {
  try {
    localStorage.setItem(DISPLAY_TIMEZONE_STORAGE_KEY, tz || "auto");
  } catch (_) {}
}

function normalizeIsoStringForParse(ts) {
  if (typeof ts !== "string") return ts;
  return ts.trim().replace(/(\.\d{3})\d+/, "$1");
}

function getBrowserOffsetLabel() {
  const offsetMinutes = -new Date().getTimezoneOffset();
  const sign = offsetMinutes >= 0 ? "+" : "-";
  const abs = Math.abs(offsetMinutes);
  const hours = Math.floor(abs / 60);
  const mins = abs % 60;
  return mins === 0
    ? `UTC${sign}${hours}`
    : `UTC${sign}${hours}:${String(mins).padStart(2, "0")}`;
}

/**
 * Parse a timestamp into date and time fields in the display time zone (default auto follows the browser).
 */
function getTimePartsInZone(ts, timeZone = getStoredDisplayTimezone()) {
  if (!ts) return null;
  const normalized = normalizeIsoStringForParse(ts);
  const d = new Date(normalized);
  if (isNaN(d.getTime())) return null;

  if (!timeZone || timeZone === "auto") {
    return {
      year: d.getFullYear(),
      month: d.getMonth() + 1,
      day: d.getDate(),
      hour: d.getHours(),
      minute: d.getMinutes(),
      second: d.getSeconds(),
      epochMs: d.getTime(),
    };
  }

  if (Object.prototype.hasOwnProperty.call(FIXED_TIMEZONE_OFFSETS_MINUTES, timeZone)) {
    const offsetMinutes = FIXED_TIMEZONE_OFFSETS_MINUTES[timeZone];
    const shifted = new Date(d.getTime() + offsetMinutes * 60000);
    return {
      year: shifted.getUTCFullYear(),
      month: shifted.getUTCMonth() + 1,
      day: shifted.getUTCDate(),
      hour: shifted.getUTCHours(),
      minute: shifted.getUTCMinutes(),
      second: shifted.getUTCSeconds(),
      epochMs: d.getTime(),
    };
  }

  try {
    const formatter = new Intl.DateTimeFormat("en-CA", {
      timeZone,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
      hourCycle: "h23",
    });
    const parts = formatter.formatToParts(d);
    const map = {};
    parts.forEach((p) => {
      if (p.type !== "literal") map[p.type] = p.value;
    });
    const hourNum = parseInt(map.hour, 10);
    return {
      year: parseInt(map.year, 10),
      month: parseInt(map.month, 10),
      day: parseInt(map.day, 10),
      hour: hourNum === 24 ? 0 : hourNum,
      minute: parseInt(map.minute, 10),
      second: parseInt(map.second, 10),
      epochMs: d.getTime(),
    };
  } catch (_) {
    return {
      year: d.getFullYear(),
      month: d.getMonth() + 1,
      day: d.getDate(),
      hour: d.getHours(),
      minute: d.getMinutes(),
      second: d.getSeconds(),
      epochMs: d.getTime(),
    };
  }
}

/**
 * Format consistently as 24-hour YYYY-MM-DD HH:mm:ss in the selected time zone,
 * so the trend chart bucketizeDetails and all modal times stay strictly consistent.
 */
function formatDateTime(ts, timeZone = getStoredDisplayTimezone()) {
  if (!ts) return "N/A";
  const parts = getTimePartsInZone(ts, timeZone);
  if (!parts) return String(ts);
  const YYYY = parts.year;
  const MM = String(parts.month).padStart(2, "0");
  const DD = String(parts.day).padStart(2, "0");
  const HH = String(parts.hour).padStart(2, "0");
  const mm = String(parts.minute).padStart(2, "0");
  const ss = String(parts.second).padStart(2, "0");
  return `${YYYY}-${MM}-${DD} ${HH}:${mm}:${ss}`;
}

function copyToClipboard(text) {
  if (navigator.clipboard && navigator.clipboard.writeText) {
    return navigator.clipboard.writeText(text);
  } else {
    return new Promise((resolve, reject) => {
      const textArea = document.createElement("textarea");
      textArea.value = text;
      textArea.style.position = "fixed";
      document.body.appendChild(textArea);
      textArea.focus();
      textArea.select();
      try {
        const successful = document.execCommand("copy");
        document.body.removeChild(textArea);
        if (successful) {
          resolve();
        } else {
          reject(new Error("Copy failed"));
        }
      } catch (err) {
        document.body.removeChild(textArea);
        reject(err);
      }
    });
  }
}

// API call helper (similar to the version in error_logs.js)
async function fetchAPI(url, options = {}) {
  try {
    const response = await fetch(url, options);

    if (response.status === 204) {
      return null; // Indicate success with no content for DELETE etc.
    }

    let responseData;
    try {
      // Clone the response to allow reading it multiple times if needed (e.g., for text fallback)
      const clonedResponse = response.clone();
      responseData = await response.json();
    } catch (e) {
      // If JSON parsing fails, try to get text, especially if response wasn't ok
      if (!response.ok) {
        const textResponse = await response.text(); // Use original response for text
        throw new Error(
          textResponse ||
            `HTTP error! status: ${response.status} - ${response.statusText}`
        );
      }
      // If response is ok but not JSON, maybe return raw text or handle differently
      console.warn("Response was not JSON for URL:", url);
      // Consider returning text or null based on expected non-JSON success cases
      return await response.text(); // Example: return text for non-JSON success
    }

    if (!response.ok) {
      // Prefer error message from API response body (already parsed as JSON)
      const message =
        responseData?.detail ||
        responseData?.message ||
        responseData?.error ||
        `HTTP error! status: ${response.status}`;
      throw new Error(message);
    }

    return responseData; // Return parsed JSON data
  } catch (error) {
    console.error(
      "API Call Failed:",
      error.message,
      "URL:",
      url,
      "Options:",
      options
    );
    // Re-throw the error so the calling function knows the operation failed
    // Add more context if possible
    throw new Error(`API request failed: ${error.message}`);
  }
}

// Add stat item animations
function initStatItemAnimations() {
  const statItems = document.querySelectorAll(".stat-item");
  statItems.forEach((item) => {
    item.addEventListener("mouseenter", () => {
      item.style.transform = "scale(1.05)";
      const icon = item.querySelector(".stat-icon");
      if (icon) {
        icon.style.opacity = "0.2";
        icon.style.transform = "scale(1.1) rotate(0deg)";
      }
    });

    item.addEventListener("mouseleave", () => {
      item.style.transform = "";
      const icon = item.querySelector(".stat-icon");
      if (icon) {
        icon.style.opacity = "";
        icon.style.transform = "";
      }
    });
  });
}

// Get the selected keys in the section of the given type
function getSelectedKeys(type) {
  let selectorRoot;
  if (type === 'attention') {
    selectorRoot = '#attentionKeysList';
  } else {
    selectorRoot = `#${type}Keys`;
  }
  const checkboxes = document.querySelectorAll(
    `${selectorRoot} .key-checkbox:checked`
  );
  return Array.from(checkboxes).map((cb) => cb.value);
}

// Update batch action button state and count for the section of the given type
function updateBatchActions(type) {
  const selectedKeys = getSelectedKeys(type);
  const count = selectedKeys.length;
  const batchActionsDiv = document.getElementById(`${type}BatchActions`);
  if (!batchActionsDiv) return;
  const selectedCountSpan = document.getElementById(`${type}SelectedCount`);
  const buttons = batchActionsDiv.querySelectorAll("button");

  if (count > 0) {
    batchActionsDiv.classList.remove("hidden");
    if (selectedCountSpan) selectedCountSpan.textContent = count;
    buttons.forEach((button) => (button.disabled = false));
  } else {
    batchActionsDiv.classList.add("hidden");
    if (selectedCountSpan) selectedCountSpan.textContent = "0";
    buttons.forEach((button) => (button.disabled = true));
  }

  // Update the select-all checkbox state
  const selectAllId = `selectAll${type.charAt(0).toUpperCase() + type.slice(1)}`;
  const selectAllCheckbox = document.getElementById(selectAllId);
  const rootId = type === 'attention' ? 'attentionKeysList' : `${type}Keys`;
  // Only consider select-all state when there are visible keys
  const visibleCheckboxes = document.querySelectorAll(
    `#${rootId} li:not([style*="display: none"]) .key-checkbox`
  );
  if (selectAllCheckbox && visibleCheckboxes.length > 0) {
    selectAllCheckbox.checked = count === visibleCheckboxes.length;
    selectAllCheckbox.indeterminate =
      count > 0 && count < visibleCheckboxes.length;
  } else if (selectAllCheckbox) {
    selectAllCheckbox.checked = false;
    selectAllCheckbox.indeterminate = false;
  }
}

// Select or deselect all keys of the given type
function toggleSelectAll(type, isChecked) {
  const rootId = type === 'attention' ? 'attentionKeysList' : `${type}Keys`;
  const listElement = document.getElementById(rootId);
  if (!listElement) return;
  const visibleCheckboxes = listElement.querySelectorAll(
    `li:not([style*="display: none"]) .key-checkbox`
  );

  visibleCheckboxes.forEach((checkbox) => {
    checkbox.checked = isChecked;
    const listItem = checkbox.closest("li[data-key]");
    if (listItem) {
      listItem.classList.toggle("selected", isChecked);
      if (type !== 'attention') {
        const key = listItem.dataset.key;
        const masterList = type === "valid" ? allValidKeys : allInvalidKeys;
        if (masterList) {
          const masterListItem = masterList.find((li) => li.dataset.key === key);
          if (masterListItem) {
            const masterCheckbox = masterListItem.querySelector(".key-checkbox");
            if (masterCheckbox) {
              masterCheckbox.checked = isChecked;
            }
          }
        }
      }
    }
  });
  updateBatchActions(type);
}

// Copy selected keys
function copySelectedKeys(type) {
  const selectedKeys = getSelectedKeys(type);

  if (selectedKeys.length === 0) {
    showNotification("No keys selected to copy", "warning");
    return;
  }

  const keysText = selectedKeys.join("\n");

  copyToClipboard(keysText)
    .then(() => {
      showNotification(
        `Copied ${selectedKeys.length} selected ${
          type === "valid" ? "valid" : "invalid"
        } keys`
      );
    })
    .catch((err) => {
      console.error("Unable to copy text: ", err);
      showNotification("Copy failed, please try again", "error");
    });
}

// Single copy is unchanged
function copyKey(key) {
  copyToClipboard(key)
    .then(() => {
      showNotification(`Key copied`);
    })
    .catch((err) => {
      console.error("Unable to copy text: ", err);
      showNotification("Copy failed, please try again", "error");
    });
}

// The showCopyStatus function is deprecated.

async function verifyKey(key, button) {
  try {
    // Disable the button and show a loading state
    button.disabled = true;
    const originalHtml = button.innerHTML;
    button.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Verifying';

    try {
      const data = await fetchAPI(`/gemini/v1beta/verify-key/${key}`, {
        method: "POST",
      });

      // Update the UI and show a modal based on the verification result
      if (data && (data.success || data.status === "valid")) {
        // Verification succeeded, show the success result
        button.style.backgroundColor = "#27ae60";
        // Use the result modal to show the success message
        showResultModal(true, "Key verified successfully");
        // The page refreshes automatically when the modal closes
      } else {
        // Verification failed, show the failure result
        const errorMsg = data.error || "Invalid key";
        button.style.backgroundColor = "#e74c3c";
        // Show the failure in the result modal; true refreshes on close
        showResultModal(false, "Key verification failed: " + errorMsg, true);
      }
    } catch (apiError) {
      console.error("Key verification API request failed:", apiError);
      showResultModal(false, `Verification request failed: ${apiError.message}`, true);
    } finally {
      // Restore the button after 1 second (if the page does not refresh)
      // Both success and failure now refresh, so this logic could be simplified or removed,
      // but it is kept in case the refresh logic changes, though it may never run
      setTimeout(() => {
        if (
          !document.getElementById("resultModal") ||
          document.getElementById("resultModal").classList.contains("hidden")
        ) {
          button.innerHTML = originalHtml;
          button.disabled = false;
          button.style.backgroundColor = "";
        }
      }, 1000);
    }
  } catch (error) {
    console.error("Verification failed:", error);
    // Make sure the button state is restored after an error (if the page does not refresh)
    // button.disabled = false; // Handled by finally, or unnecessary because of the refresh
    // button.innerHTML = '<i class="fas fa-check-circle"></i> Verify';
    showResultModal(false, "Verification processing failed: " + error.message, true); // Set to true to refresh on close
  }
}

async function resetKeyFailCount(key, button) {
  try {
    // Disable the button and show a loading state
    button.disabled = true;
    const originalHtml = button.innerHTML;
    button.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Resetting';

    const data = await fetchAPI(`/gemini/v1beta/reset-fail-count/${key}`, {
      method: "POST",
    });

    // Update the UI based on the reset result
    if (data.success) {
      showNotification("Failure count reset");
      // On success, keep the green background briefly, then sync panel data without reloading
      button.style.backgroundColor = "#27ae60";
      setTimeout(async () => {
        await refreshDashboardData({ notify: false });
      }, 500);
    } else {
      const errorMsg = data.message || "Reset failed";
      showNotification("Reset failed: " + errorMsg, "error");
      // On failure, keep the red background briefly
      button.style.backgroundColor = "#e74c3c";
      // If it failed, restore the button after 1 second
      setTimeout(() => {
        button.innerHTML = originalHtml;
        button.disabled = false;
        button.style.backgroundColor = "";
      }, 1000);
    }

    // Button restore logic has moved into the success and failure branches
  } catch (apiError) {
    console.error("Reset failed:", apiError);
    showNotification(`Reset request failed: ${apiError.message}`, "error");
    // Make sure the button state is restored after an error
    button.disabled = false;
    button.innerHTML = '<i class="fas fa-redo-alt"></i> Reset'; // Restore the original icon and text
    button.style.backgroundColor = ""; // Clear any background color that was set
  }
}

// Show the reset confirmation modal (based on selected keys)
function showResetModal(type) {
  const modalElement = document.getElementById("resetModal");
  const titleElement = document.getElementById("resetModalTitle");
  const messageElement = document.getElementById("resetModalMessage");
  const confirmButton = document.getElementById("confirmResetBtn");

  const selectedKeys = getSelectedKeys(type);
  const count = selectedKeys.length;

  // Set the title and message
  titleElement.textContent = "Batch reset failure counts";
  if (count > 0) {
    messageElement.textContent = `Reset the failure count for the ${count} selected ${
      type === "valid" ? "valid" : "invalid"
    } keys?`;
    confirmButton.disabled = false; // Make sure the button is enabled
  } else {
    // Should not happen, since the button is disabled when nothing is selected
    messageElement.textContent = `First select the ${
      type === "valid" ? "valid" : "invalid"
    } keys to reset.`;
    confirmButton.disabled = true;
  }

  // Set the confirm button handler
  confirmButton.onclick = () => executeResetAll(type);

  // Show the modal, making sure it is on top
  modalElement.style.zIndex = '1001';
  modalElement.classList.remove("hidden");
}

function closeResetModal() {
  document.getElementById("resetModal").classList.add("hidden");
}

// Trigger showing the modal
function resetAllKeysFailCount(type, event) {
  // Stop event propagation
  if (event) {
    event.stopPropagation();
  }

  // Show the confirmation modal
  showResetModal(type);
}

// Global abort controller for streaming detail loading
let currentSuccessDetailAbortController = null;
// Tracks whether closing the current result modal should refresh panel data
let currentResultModalAutoReload = false;

// Close the modal and, depending on the parameter, update page data without reloading
function closeResultModal(reload) {
  // Silently abort any in-progress detail stream request
  if (currentSuccessDetailAbortController) {
    try {
      currentSuccessDetailAbortController.abort();
    } catch (_) {}
    currentSuccessDetailAbortController = null;
  }
  const shouldReload =
    reload !== undefined ? Boolean(reload) : currentResultModalAutoReload;
  currentResultModalAutoReload = false;
  document.getElementById("resultModal").classList.add("hidden");
  if (shouldReload) {
    refreshDashboardData({ notify: false });
  }
}

// Show the operation result modal (generic version)
function showResultModal(success, message, autoReload = true) {
  currentResultModalAutoReload = Boolean(autoReload);
  const modalElement = document.getElementById("resultModal");
  const titleElement = document.getElementById("resultModalTitle");
  const messageElement = document.getElementById("resultModalMessage");
  const iconElement = document.getElementById("resultIcon");
  const confirmButton = document.getElementById("resultModalConfirmBtn");

  // Set the title
  titleElement.textContent = success ? "Operation succeeded" : "Operation failed";

  // Set the icon
  if (success) {
    iconElement.innerHTML =
      '<i class="fas fa-check-circle text-success-500"></i>';
    iconElement.className = "text-6xl mb-3 text-success-500"; // Slightly larger icon
  } else {
    iconElement.innerHTML =
      '<i class="fas fa-times-circle text-danger-500"></i>';
    iconElement.className = "text-6xl mb-3 text-danger-500"; // Slightly larger icon
  }

  // Clear existing content and set the new message
  messageElement.innerHTML = ""; // Clear
  if (typeof message === "string") {
    // Plain string messages keep the original logic
    const messageDiv = document.createElement("div");
    messageDiv.innerText = message; // Use innerText to prevent XSS
    messageElement.appendChild(messageDiv);
  } else if (message instanceof Node) {
    // DOM nodes are appended directly
    messageElement.appendChild(message);
  } else {
    // Convert other types to strings
    const messageDiv = document.createElement("div");
    messageDiv.innerText = String(message);
    messageElement.appendChild(messageDiv);
  }

  // Set the confirm button click handler
  confirmButton.onclick = () => closeResultModal(autoReload);

  // Show the modal
  modalElement.classList.remove("hidden");
}

// Dedicated modal for batch verification results
function showVerificationResultModal(data) {
  const modalElement = document.getElementById("resultModal");
  const titleElement = document.getElementById("resultModalTitle");
  const messageElement = document.getElementById("resultModalMessage");
  const iconElement = document.getElementById("resultIcon");
  const confirmButton = document.getElementById("resultModalConfirmBtn");

  const successfulKeys = data.successful_keys || [];
  const failedKeys = data.failed_keys || {};
  const validCount = data.valid_count || 0;
  const invalidCount = data.invalid_count || 0;

  // Set the title and icon
  titleElement.textContent = "Batch verification results";
  if (invalidCount === 0 && validCount > 0) {
    iconElement.innerHTML =
      '<i class="fas fa-check-double text-success-500"></i>';
    iconElement.className = "text-6xl mb-3 text-success-500";
  } else if (invalidCount > 0 && validCount > 0) {
    iconElement.innerHTML =
      '<i class="fas fa-exclamation-triangle text-warning-500"></i>';
    iconElement.className = "text-6xl mb-3 text-warning-500";
  } else if (invalidCount > 0 && validCount === 0) {
    iconElement.innerHTML =
      '<i class="fas fa-times-circle text-danger-500"></i>';
    iconElement.className = "text-6xl mb-3 text-danger-500";
  } else {
    // Both are 0, or another case
    iconElement.innerHTML = '<i class="fas fa-info-circle text-gray-500"></i>';
    iconElement.className = "text-6xl mb-3 text-gray-500";
  }

  // Build the detail content
  messageElement.innerHTML = ""; // Clear

  const summaryDiv = document.createElement("div");
  summaryDiv.className = "text-center mb-4 text-lg";
  summaryDiv.innerHTML = `Verification complete: <span class="font-semibold text-success-600">${validCount}</span> succeeded, <span class="font-semibold text-danger-600">${invalidCount}</span> failed.`;
  messageElement.appendChild(summaryDiv);

  // Success list
  if (successfulKeys.length > 0) {
    const successDiv = document.createElement("div");
    successDiv.className = "mb-3";
    const successHeader = document.createElement("div");
    successHeader.className = "flex justify-between items-center mb-1";
    successHeader.innerHTML = `<h4 class="font-semibold text-success-700">Successful keys (${successfulKeys.length}):</h4>`;

    const copySuccessBtn = document.createElement("button");
    copySuccessBtn.className =
      "px-2 py-0.5 bg-green-100 hover:bg-green-200 text-green-700 text-xs rounded transition-colors";
    copySuccessBtn.innerHTML = '<i class="fas fa-copy mr-1"></i>Copy all';
    copySuccessBtn.onclick = (e) => {
      e.stopPropagation();
      copyToClipboard(successfulKeys.join("\n"))
        .then(() =>
          showNotification(
            `Copied ${successfulKeys.length} successful keys`,
            "success"
          )
        )
        .catch(() => showNotification("Copy failed", "error"));
    };
    successHeader.appendChild(copySuccessBtn);
    successDiv.appendChild(successHeader);

    const successList = document.createElement("ul");
    successList.className =
      "list-disc list-inside text-sm text-gray-600 max-h-20 overflow-y-auto bg-gray-50 p-2 rounded border border-gray-200";
    successfulKeys.forEach((key) => {
      const li = document.createElement("li");
      li.className = "font-mono";
      // Store full key in dataset for potential future use, display masked
      li.dataset.fullKey = key;
      li.textContent =
        key.substring(0, 4) + "..." + key.substring(key.length - 4);
      successList.appendChild(li);
    });
    successDiv.appendChild(successList);
    messageElement.appendChild(successDiv);
  }

  // Failure list, grouped by error code
  if (Object.keys(failedKeys).length > 0) {
    const failDiv = document.createElement("div");
    failDiv.className = "mb-1"; // Reduce the bottom margin
    const failHeader = document.createElement("div");
    failHeader.className = "flex justify-between items-center mb-1";
    failHeader.innerHTML = `<h4 class="font-semibold text-danger-700">Failed keys (${
      Object.keys(failedKeys).length
    }):</h4>`;

    const copyFailBtn = document.createElement("button");
    copyFailBtn.className =
      "px-2 py-0.5 bg-red-100 hover:bg-red-200 text-red-700 text-xs rounded transition-colors";
    copyFailBtn.innerHTML = '<i class="fas fa-copy mr-1"></i>Copy all';
    const failedKeysArray = Object.keys(failedKeys); // Get array of failed keys
    copyFailBtn.onclick = (e) => {
      e.stopPropagation();
      copyToClipboard(failedKeysArray.join("\n"))
        .then(() =>
          showNotification(
            `Copied ${failedKeysArray.length} failed keys`,
            "success"
          )
        )
        .catch(() => showNotification("Copy failed", "error"));
    };
    failHeader.appendChild(copyFailBtn);
    failDiv.appendChild(failHeader);

    // Group failed keys by error code
    const errorGroups = {};
    Object.entries(failedKeys).forEach(([key, error]) => {
      // Extract the error code, or use the full error message as the group key
      let errorCode = error["error_code"];
      let errorMessage = error["error_message"];
      
      if (!errorGroups[errorCode]) {
        errorGroups[errorCode] = [];
      }
      errorGroups[errorCode].push({ key, errorMessage });
    });

    // Create the grouped display container
    const groupsContainer = document.createElement("div");
    groupsContainer.className = "space-y-3 max-h-64 overflow-y-auto bg-red-50 p-2 rounded border border-red-200";

    // Display by error code group
    Object.entries(errorGroups).forEach(([errorCode, keyErrorPairs]) => {
      const groupDiv = document.createElement("div");
      groupDiv.className = "border border-red-300 rounded-lg bg-white p-2";

      // Error code heading
      const groupHeader = document.createElement("div");
      groupHeader.className = "flex justify-between items-center mb-2 cursor-pointer";
      groupHeader.innerHTML = `
        <div class="flex items-center gap-2">
          <i class="fas fa-chevron-down group-toggle-icon text-red-600 transition-transform duration-200"></i>
          <h5 class="font-semibold text-red-700 text-sm">Error code: ${esc(errorCode)}</h5>
          <span class="bg-red-100 text-red-600 px-2 py-0.5 rounded-full text-xs font-medium">${keyErrorPairs.length} keys</span>
        </div>
        <button class="px-2 py-0.5 bg-red-200 hover:bg-red-300 text-red-700 text-xs rounded transition-colors group-copy-btn">
          <i class="fas fa-copy mr-1"></i>Copy group keys
        </button>
      `;

      // Copy the keys in this group
      const groupCopyBtn = groupHeader.querySelector('.group-copy-btn');
      groupCopyBtn.onclick = (e) => {
        e.stopPropagation();
        const groupKeys = keyErrorPairs.map(pair => pair.key);
        copyToClipboard(groupKeys.join("\n"))
          .then(() =>
            showNotification(
              `Copied ${groupKeys.length} keys (error code: ${errorCode})`,
              "success"
            )
          )
          .catch(() => showNotification("Copy failed", "error"));
      };

      // Key list container
      const keysList = document.createElement("div");
      keysList.className = "group-keys-list space-y-1";

      keyErrorPairs.forEach(({ key, errorMessage }) => {
        const keyItem = document.createElement("div");
        keyItem.className = "flex flex-col items-start bg-gray-50 p-2 rounded border";

        const keySpanContainer = document.createElement("div");
        keySpanContainer.className = "flex justify-between items-center w-full";

        const keySpan = document.createElement("span");
        keySpan.className = "font-mono text-sm";
        keySpan.dataset.fullKey = key;
        keySpan.textContent = key.substring(0, 4) + "..." + key.substring(key.length - 4);

        const detailsButton = document.createElement("button");
        detailsButton.className = "ml-2 px-2 py-0.5 bg-red-200 hover:bg-red-300 text-red-700 text-xs rounded transition-colors";
        detailsButton.innerHTML = '<i class="fas fa-info-circle mr-1"></i>Details';
        detailsButton.dataset.error = errorMessage;
        detailsButton.onclick = (e) => {
          e.stopPropagation();
          const button = e.currentTarget;
          const keyItem = button.closest(".bg-gray-50");
          const errorMsg = button.dataset.error;
          const errorDetailsId = `error-details-${key.replace(/[^a-zA-Z0-9]/g, "")}`;
          let errorDiv = keyItem.querySelector(`#${errorDetailsId}`);

          if (errorDiv) {
            errorDiv.remove();
            button.innerHTML = '<i class="fas fa-info-circle mr-1"></i>Details';
          } else {
            errorDiv = document.createElement("div");
            errorDiv.id = errorDetailsId;
            errorDiv.className = "w-full mt-2 text-xs text-red-600 bg-red-50 p-2 rounded border border-red-100 whitespace-pre-wrap break-words";
            errorDiv.textContent = errorMsg;
            keyItem.appendChild(errorDiv);
            button.innerHTML = '<i class="fas fa-chevron-up mr-1"></i>Collapse';
          }
        };

        keySpanContainer.appendChild(keySpan);
        keySpanContainer.appendChild(detailsButton);
        keyItem.appendChild(keySpanContainer);
        keysList.appendChild(keyItem);
      });

      // Group collapse and expand
      groupHeader.onclick = (e) => {
        if (e.target.closest('.group-copy-btn')) return; // Keep the copy button from toggling collapse
        
        const toggleIcon = groupHeader.querySelector('.group-toggle-icon');
        const isCollapsed = keysList.style.display === 'none';
        
        if (isCollapsed) {
          keysList.style.display = 'block';
          toggleIcon.style.transform = 'rotate(0deg)';
        } else {
          keysList.style.display = 'none';
          toggleIcon.style.transform = 'rotate(-90deg)';
        }
      };

      groupDiv.appendChild(groupHeader);
      groupDiv.appendChild(keysList);
      groupsContainer.appendChild(groupDiv);
    });

    failDiv.appendChild(groupsContainer);
    messageElement.appendChild(failDiv);
  }

  // Set the confirm button click handler; always refresh panel data automatically
  currentResultModalAutoReload = true;
  confirmButton.onclick = () => closeResultModal(true);

  // Show the modal
  modalElement.classList.remove("hidden");
}

async function executeResetAll(type) {
  closeResetModal();
  const keysToReset = getSelectedKeys(type);
  if (keysToReset.length === 0) {
    showNotification("No keys selected to reset", "warning");
    return;
  }

  showProgressModal(`Resetting failure counts for ${keysToReset.length} keys`);

  let successCount = 0;
  let failCount = 0;

  for (let i = 0; i < keysToReset.length; i++) {
    const key = keysToReset[i];
    const keyDisplay = `${key.substring(0, 4)}...${key.substring(
      key.length - 4
    )}`;
    updateProgress(i, keysToReset.length, `Resetting: ${keyDisplay}`);

    try {
      const data = await fetchAPI(`/gemini/v1beta/reset-fail-count/${key}`, {
        method: "POST",
      });
      if (data.success) {
        successCount++;
        addProgressLog(`✅ ${keyDisplay}: Reset succeeded`);
      } else {
        failCount++;
        addProgressLog(
          `❌ ${keyDisplay}: Reset failed - ${data.message || "Unknown error"}`,
          true
        );
      }
    } catch (apiError) {
      failCount++;
      addProgressLog(`❌ ${keyDisplay}: Request failed - ${apiError.message}`, true);
    }
  }

  updateProgress(
    keysToReset.length,
    keysToReset.length,
    `Reset complete! Succeeded: ${successCount}, failed: ${failCount}`
  );
}

function scrollToTop() {
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function scrollToBottom() {
  window.scrollTo({ top: document.body.scrollHeight, behavior: "smooth" });
}

// Remove this function, since it may be interfering with button display
// The HTML already shows the scroll buttons with flex, so no extra JavaScript control is needed
// function updateScrollButtons() {
//     // Do nothing
// }

let isDashboardRefreshing = false;

/**
 * Fetch and update in place the top stat cards and key list title counts
 */
async function fetchAndRenderSummaryStats() {
  try {
    const data = await fetchAPI("/api/stats/summary");
    if (!data || data.error) return;

    const updateStatValue = (id, newVal) => {
      const el = document.getElementById(id);
      if (!el || newVal === undefined || newVal === null) return;
      const strVal = String(newVal);
      el.dataset.originalValue = strVal;
      if (el.textContent.trim() !== strVal) {
        el.style.transition = "opacity 0.15s ease";
        el.style.opacity = "0.4";
        setTimeout(() => {
          el.textContent = strVal;
          el.style.opacity = "1";
        }, 100);
      }
    };

    const totalKeysHeader = document.getElementById("totalKeysHeader");
    if (totalKeysHeader && data.total_keys !== undefined) {
      totalKeysHeader.textContent = `Total: ${data.total_keys}`;
    }
    updateStatValue("totalKeysValue", data.total_keys);
    updateStatValue("validKeysValue", data.valid_key_count);
    updateStatValue("invalidKeysValue", data.invalid_key_count);

    const validTitle = document.getElementById("validKeysListTitle");
    if (validTitle && data.valid_key_count !== undefined) {
      validTitle.textContent = `Valid keys (${data.valid_key_count})`;
    }
    const invalidTitle = document.getElementById("invalidKeysListTitle");
    if (invalidTitle && data.invalid_key_count !== undefined) {
      invalidTitle.textContent = `Invalid keys (${data.invalid_key_count})`;
    }

    const apiStats = data.api_stats || {};
    if (apiStats.calls_month) {
      const callsMonthHeader = document.getElementById("callsMonthHeader");
      if (callsMonthHeader && apiStats.calls_month.total !== undefined) {
        callsMonthHeader.textContent = `This month: ${apiStats.calls_month.total}`;
      }
    }

    const periodCardConfigs = [
      { period: "1m", key: "calls_1m", cardId: "calls1mCard", valueId: "calls1mValue" },
      { period: "1h", key: "calls_1h", cardId: "calls1hCard", valueId: "calls1hValue" },
      { period: "24h", key: "calls_24h", cardId: "calls24hCard", valueId: "calls24hValue" },
      { period: "today", key: "calls_today", cardId: "callsTodayCard", valueId: "callsTodayValue" },
    ];

    periodCardConfigs.forEach(({ period, key, cardId, valueId }) => {
      const periodStats = apiStats[key];
      if (!periodStats) return;
      updateStatValue(valueId, periodStats.total);
      const cardEl = document.getElementById(cardId);
      if (cardEl) {
        cardEl.onclick = () =>
          showApiCallDetails(
            period,
            String(periodStats.total ?? 0),
            String(periodStats.success ?? 0),
            String(periodStats.failure ?? 0)
          );
      }
    });
  } catch (err) {
    console.error("Failed to refresh summary stats:", err);
  }
}

/**
 * Sync all panel sections without reloading (keeps current page, filters, status code and chart time range)
 * @param {{ notify?: boolean }} [options]
 */
async function refreshDashboardData(options = { notify: true }) {
  if (isDashboardRefreshing) return;
  isDashboardRefreshing = true;

  try {
    await Promise.allSettled([
      fetchAndRenderSummaryStats(),
      renderApiChart(currentChartPeriod),
      fetchAndRenderAttentionKeys(currentStatus, getLimit(), { smooth: true }),
      fetchAndDisplayKeys("valid", validCurrentPage || 1, { smooth: true }),
      fetchAndDisplayKeys("invalid", invalidCurrentPage || 1, { smooth: true }),
    ]);
    if (options && options.notify) {
      showNotification("Monitoring data refreshed", "success");
    }
  } finally {
    isDashboardRefreshing = false;
  }
}

async function refreshPage(button) {
  if (button && button.disabled) return;
  const icon = button ? button.querySelector("i") : null;
  if (button) {
    button.classList.add("loading");
    button.disabled = true;
  }
  if (icon) icon.classList.add("fa-spin");

  try {
    await refreshDashboardData({ notify: true });
  } finally {
    if (icon) icon.classList.remove("fa-spin");
    if (button) {
      button.classList.remove("loading");
      button.disabled = false;
    }
  }
}

// Expand or collapse section content with a smooth animation.
// @param {HTMLElement} header - The clicked section header element.
// @param {string} sectionId - (Currently unused, but could target more precisely) ID of the associated content section.
function toggleSection(header, sectionId) {
  const toggleIcon = header.querySelector(".toggle-icon");
  // The content element is the .key-content div inside the card
  const card = header.closest(".stats-card");
  const content = card ? card.querySelector(".key-content") : null;

  // The batch action bar and pagination can also affect the animated height calculation
  const batchActions = card ? card.querySelector('[id$="BatchActions"]') : null;
  const pagination = card
    ? card.querySelector('[id$="PaginationControls"]')
    : null;

  if (!toggleIcon || !content) {
    console.error(
      "Toggle section failed: Icon or content element not found. Header:",
      header,
      "SectionId:",
      sectionId
    );
    return;
  }

  const isCollapsed = content.classList.contains("collapsed");
  toggleIcon.classList.toggle("collapsed", !isCollapsed); // Update the arrow icon direction

  if (isCollapsed) {
    // --- Prepare the expand animation ---
    content.classList.remove("collapsed"); // Remove the collapsed class to apply expanded styles

    // Step 1: reset inline styles so CSS controls the initial hidden state (usually maxHeight: 0, opacity: 0).
    //        Also make sure overflow is hidden before the animation starts.
    content.style.maxHeight = ""; // Clear any inline maxHeight
    content.style.opacity = ""; // Clear any inline opacity
    content.style.paddingTop = ""; // Clear inline padding
    content.style.paddingBottom = "";
    content.style.overflow = "hidden"; // Hide overflowing content during the animation

    // Step 2: use requestAnimationFrame (rAF) so the browser has applied the style reset above
    //        before computing scrollHeight (especially if CSS has transitions).
    requestAnimationFrame(() => {
      // Step 3: compute the target height of the content area.
      //        This includes the content scrollHeight plus any visible batch action bar and pagination.
      let targetHeight = content.scrollHeight;

      if (batchActions && !batchActions.classList.contains("hidden")) {
        targetHeight += batchActions.offsetHeight;
      }
      if (pagination && pagination.offsetHeight > 0) {
        // Try to read the pagination margin-top for a more accurate height
        const paginationStyle = getComputedStyle(pagination);
        const paginationMarginTop = parseFloat(paginationStyle.marginTop) || 0;
        targetHeight += pagination.offsetHeight + paginationMarginTop;
      }

      // Step 4: set maxHeight and opacity to trigger the CSS transition to the expanded state.
      content.style.maxHeight = targetHeight + "px";
      content.style.opacity = "1";
      // Assumes expanded padding of 1rem (p-4 in Tailwind). Adjust as needed.
      content.style.paddingTop = "1rem";
      content.style.paddingBottom = "1rem";

      // Step 5: listen for transitionend. After the animation, remove maxHeight so content can resize,
      //        and set overflow to visible so later changes are not clipped.
      content.addEventListener(
        "transitionend",
        function onExpansionEnd() {
          content.removeEventListener("transitionend", onExpansionEnd); // Clean up the listener
          // Check again that it is still expanded (avoids errors on rapid clicks)
          if (!content.classList.contains("collapsed")) {
            content.style.maxHeight = ""; // Let the content size itself
            content.style.overflow = "visible"; // Allow content to overflow (if needed)
          }
        },
        { once: true }
      ); // Make sure the listener runs only once
    });
  } else {
    // --- Prepare the collapse animation ---
    // Step 1: get the current visible height of the content area.
    //        Needed to transition smoothly from the rendered height to 0.
    let currentVisibleHeight = content.scrollHeight; // scrollHeight should already be the inner height including padding
    if (batchActions && !batchActions.classList.contains("hidden")) {
      currentVisibleHeight += batchActions.offsetHeight;
    }
    if (pagination && pagination.offsetHeight > 0) {
      const paginationStyle = getComputedStyle(pagination);
      const paginationMarginTop = parseFloat(paginationStyle.marginTop) || 0;
      currentVisibleHeight += pagination.offsetHeight + paginationMarginTop;
    }

    // Step 2: set maxHeight to the computed visible height so the transition starts from it.
    //        Also make sure overflow is hidden before the animation starts.
    content.style.maxHeight = currentVisibleHeight + "px";
    content.style.overflow = "hidden";

    // Step 3: use requestAnimationFrame (rAF) so the browser has applied the maxHeight above.
    requestAnimationFrame(() => {
      // Step 4: transition to the collapsed state: maxHeight and padding to 0, opacity to 0.
      content.style.maxHeight = "0px";
      content.style.opacity = "0";
      content.style.paddingTop = "0";
      content.style.paddingBottom = "0";
      // Add the collapsed class once the animation starts (or is about to) so CSS applies the final collapsed style.
      content.classList.add("collapsed");
    });
  }
}

// filterValidKeys has been replaced by filterAndSearchValidKeys; this function is left empty or can be removed
function filterValidKeys() {
  // This function is now handled by filterAndSearchValidKeys
  // Kept for now to avoid breaking any potential legacy calls, but should be removed later.
  filterAndSearchValidKeys();
}

// --- Initialization Helper Functions ---
function initializePageAnimationsAndEffects() {
  initStatItemAnimations(); // Already an external function

  const animateCounters = () => {
    const statValues = document.querySelectorAll(".stat-value");
    statValues.forEach((valueElement) => {
      const finalValue = parseInt(valueElement.textContent, 10);
      if (!isNaN(finalValue)) {
        if (!valueElement.dataset.originalValue) {
          valueElement.dataset.originalValue = valueElement.textContent;
        }
        let startValue = 0;
        const duration = 1500;
        const startTime = performance.now();
        const updateCounter = (currentTime) => {
          const elapsedTime = currentTime - startTime;
          if (elapsedTime < duration) {
            const progress = elapsedTime / duration;
            const easeOutValue = 1 - Math.pow(1 - progress, 3);
            const currentValue = Math.floor(easeOutValue * finalValue);
            valueElement.textContent = currentValue;
            requestAnimationFrame(updateCounter);
          } else {
            valueElement.textContent = valueElement.dataset.originalValue;
          }
        };
        requestAnimationFrame(updateCounter);
      }
    });
  };
  setTimeout(animateCounters, 300);

  document.querySelectorAll(".stats-card").forEach((card) => {
    card.addEventListener("mouseenter", () => {
      card.classList.add("shadow-lg");
      card.style.transform = "translateY(-2px)";
    });
    card.addEventListener("mouseleave", () => {
      card.classList.remove("shadow-lg");
      card.style.transform = "";
    });
  });
}

function initializeSectionToggleListeners() {
  document.querySelectorAll(".stats-card-header").forEach((header) => {
    if (header.querySelector(".toggle-icon")) {
      header.addEventListener("click", (event) => {
        if (event.target.closest("input, label, button, select")) {
          return;
        }
        const card = header.closest(".stats-card");
        const content = card ? card.querySelector(".key-content") : null;
        const sectionId = content ? content.id : null;
        if (sectionId) {
          toggleSection(header, sectionId);
        } else {
          console.warn("Could not determine sectionId for toggle.");
        }
      });
    }
  });
}

function initializeKeyFilterControls() {
  const thresholdInput = document.getElementById("failCountThreshold");
  if (thresholdInput) {
    thresholdInput.addEventListener("input", filterValidKeys);
  }
  
  // Add filter control listeners for invalid keys
  const invalidThresholdInput = document.getElementById("invalidFailCountThreshold");
  if (invalidThresholdInput) {
    invalidThresholdInput.addEventListener("input", () => fetchAndDisplayKeys('invalid', 1));
  }
}

function initializeGlobalBatchVerificationHandlers() {
  window.showVerifyModal = function (type, event) {
    if (event) {
      event.stopPropagation();
    }
    const modalElement = document.getElementById("verifyModal");
    const titleElement = document.getElementById("verifyModalTitle");
    const messageElement = document.getElementById("verifyModalMessage");
    const confirmButton = document.getElementById("confirmVerifyBtn");
    const selectedKeys = getSelectedKeys(type);
    const count = selectedKeys.length;
    titleElement.textContent = "Batch verify keys";
    if (count > 0) {
      messageElement.textContent = `Verify the ${count} selected ${
        type === "valid" ? "valid" : "invalid"
      } keys? This may take some time.`;
      confirmButton.disabled = false;
    } else {
      messageElement.textContent = `First select the ${
        type === "valid" ? "valid" : "invalid"
      } keys to verify.`;
      confirmButton.disabled = true;
    }
    confirmButton.onclick = () => executeVerifyAll(type);
    modalElement.classList.remove("hidden");
  };

  window.closeVerifyModal = function () {
    document.getElementById("verifyModal").classList.add("hidden");
  };

  async function executeVerifyAll(type) {
    closeVerifyModal();
    const keysToVerify = getSelectedKeys(type);
    if (keysToVerify.length === 0) {
      showNotification("No keys selected to verify", "warning");
      return;
    }

    const batchSizeInput = document.getElementById("batchSize");
    const batchSize = parseInt(batchSizeInput.value, 10) || 10;

    showProgressModal(`Verifying ${keysToVerify.length} keys`);

    let allSuccessfulKeys = [];
    let allFailedKeys = {};
    let processedCount = 0;

    for (let i = 0; i < keysToVerify.length; i += batchSize) {
      const batch = keysToVerify.slice(i, i + batchSize);
      const progressText = `Verifying batch ${Math.floor(i / batchSize) + 1} / ${Math.ceil(keysToVerify.length / batchSize)} (keys ${i + 1}-${Math.min(i + batchSize, keysToVerify.length)})`;
      
      updateProgress(i, keysToVerify.length, progressText);
      addProgressLog(`Processing batch: ${batch.length} keys...`);

      try {
        const options = {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ keys: batch }),
        };
        const data = await fetchAPI(`/gemini/v1beta/verify-selected-keys`, options);

        if (data) {
          if (data.successful_keys && data.successful_keys.length > 0) {
            allSuccessfulKeys = allSuccessfulKeys.concat(data.successful_keys);
            addProgressLog(`✅ Batch succeeded: ${data.successful_keys.length}`);
          }
          if (data.failed_keys && Object.keys(data.failed_keys).length > 0) {
            Object.assign(allFailedKeys, data.failed_keys);
             addProgressLog(`❌ Batch failed: ${Object.keys(data.failed_keys).length}`, true);
          }
        } else {
           addProgressLog(`- Batch returned no data`, true);
        }
      } catch (apiError) {
         addProgressLog(`❌ Batch request failed: ${apiError.message}`, true);
         // Mark all keys in this batch as failed due to API error
         batch.forEach(key => {
            allFailedKeys[key] = apiError.message;
         });
      }
      processedCount += batch.length;
      updateProgress(processedCount, keysToVerify.length, progressText);
    }

    updateProgress(
      keysToVerify.length,
      keysToVerify.length,
      `All batches verified!`
    );
    
    // Close progress modal and show final results
    closeProgressModal(false); // Don't reload yet
    showVerificationResultModal({
        successful_keys: allSuccessfulKeys,
        failed_keys: allFailedKeys,
        valid_count: allSuccessfulKeys.length,
        invalid_count: Object.keys(allFailedKeys).length
    });
  }
}

// --- Progress bar modal functions ---
function showProgressModal(title) {
  const modal = document.getElementById("progressModal");
  const titleElement = document.getElementById("progressModalTitle");
  const statusText = document.getElementById("progressStatusText");
  const progressBar = document.getElementById("progressBar");
  const progressPercentage = document.getElementById("progressPercentage");
  const progressLog = document.getElementById("progressLog");
  const closeButton = document.getElementById("progressModalCloseBtn");
  const closeIcon = document.getElementById("closeProgressModalBtn");

  titleElement.textContent = title;
  statusText.textContent = "Preparing...";
  progressBar.style.width = "0%";
  progressPercentage.textContent = "0%";
  progressLog.innerHTML = "";
  closeButton.disabled = true;
  closeIcon.disabled = true;

  modal.classList.remove("hidden");
}

function updateProgress(processed, total, status) {
  const progressBar = document.getElementById("progressBar");
  const progressPercentage = document.getElementById("progressPercentage");
  const statusText = document.getElementById("progressStatusText");
  const closeButton = document.getElementById("progressModalCloseBtn");
  const closeIcon = document.getElementById("closeProgressModalBtn");

  const percentage = total > 0 ? Math.round((processed / total) * 100) : 0;
  progressBar.style.width = `${percentage}%`;
  progressPercentage.textContent = `${percentage}%`;
  statusText.textContent = status;

  if (processed === total) {
    closeButton.disabled = false;
    closeIcon.disabled = false;
  }
}

function addProgressLog(message, isError = false) {
  const progressLog = document.getElementById("progressLog");
  const logEntry = document.createElement("div");
  logEntry.textContent = message;
  logEntry.className = isError
    ? "text-danger-600"
    : "text-gray-700";
  progressLog.appendChild(logEntry);
  progressLog.scrollTop = progressLog.scrollHeight; // Auto-scroll to bottom
}

function closeProgressModal(reload = false) {
  const modal = document.getElementById("progressModal");
  modal.classList.add("hidden");
  if (reload) {
    refreshDashboardData({ notify: false });
  }
}

function initializeKeySelectionListeners() {
  const setupEventListenersForList = (listId, keyType) => {
    const listElement = document.getElementById(listId);
    if (!listElement) return;

    // Event delegation for clicks on list items to toggle checkbox
    listElement.addEventListener("click", (event) => {
      const listItem = event.target.closest("li[data-key]");
      if (!listItem) return;

      // Do not toggle if a button, a link, or any element explicitly designed for interaction within the li was clicked
      if (
        event.target.closest(
          "button, a, input[type='button'], input[type='submit']"
        )
      ) {
        let currentTarget = event.target;
        let isInteractiveElementClick = false;
        while (currentTarget && currentTarget !== listItem) {
          if (
            currentTarget.tagName === "BUTTON" ||
            currentTarget.tagName === "A" ||
            (currentTarget.tagName === "INPUT" &&
              ["button", "submit"].includes(currentTarget.type))
          ) {
            isInteractiveElementClick = true;
            break;
          }
          currentTarget = currentTarget.parentElement;
        }
        if (isInteractiveElementClick) return;
      }

      const checkbox = listItem.querySelector(".key-checkbox");
      if (checkbox) {
        checkbox.checked = !checkbox.checked;
        checkbox.dispatchEvent(new Event("change", { bubbles: true }));
      }
    });

    // Event delegation for 'change' event on checkboxes within the list
    listElement.addEventListener("change", (event) => {
      if (event.target.classList.contains("key-checkbox")) {
        const checkbox = event.target; // This is the checkbox in the DOM
        const listItem = checkbox.closest("li[data-key]"); // This is the LI in the DOM

        if (listItem) {
          listItem.classList.toggle("selected", checkbox.checked);

          // Sync with master array (only for valid/invalid lists)
          if (keyType !== 'attention') {
            const key = listItem.dataset.key;
            const masterList =
              keyType === "valid" ? allValidKeys : allInvalidKeys;
            if (masterList) {
              const masterListItem = masterList.find(
                (li) => li.dataset.key === key
              );
              if (masterListItem) {
                const masterCheckbox =
                  masterListItem.querySelector(".key-checkbox");
                if (masterCheckbox) {
                  masterCheckbox.checked = checkbox.checked;
                }
              }
            }
          }
        }
        updateBatchActions(keyType);
      }
    });
  };

  setupEventListenersForList("validKeys", "valid");
  setupEventListenersForList("invalidKeys", "invalid");
  setupEventListenersForList("attentionKeysList", "attention");
}


// Debounce function
function debounce(func, delay) {
    let timeout;
    return function(...args) {
        const context = this;
        clearTimeout(timeout);
        timeout = setTimeout(() => func.apply(context, args), delay);
    };
}


// --- Key List Display & Pagination ---

/**
 * Fetches and displays keys.
 * @param {string} type 'valid' or 'invalid'
 * @param {number} page Page number (1-based)
 * @param {{ smooth?: boolean }} [options]
 */
async function fetchAndDisplayKeys(type, page = 1, options = {}) {
    const listElement = document.getElementById(`${type}Keys`);
    const paginationControls = document.getElementById(`${type}PaginationControls`);
    if (!listElement || !paginationControls) return;

    const hasExistingItems = listElement.querySelectorAll("li[data-key]").length > 0;
    const useSmoothTransition = Boolean(options && options.smooth) || hasExistingItems;

    // Record checked and revealed state before refreshing, then restore it seamlessly
    const previouslyCheckedKeys = new Set(getSelectedKeys(type));
    const previouslyRevealedKeys = new Set();
    listElement.querySelectorAll("li[data-key]").forEach((li) => {
        const keyTextEl = li.querySelector(".key-text");
        if (keyTextEl && keyTextEl.dataset.fullKey && keyTextEl.textContent === keyTextEl.dataset.fullKey) {
            previouslyRevealedKeys.add(li.dataset.key);
        }
    });

    if (useSmoothTransition) {
        listElement.style.transition = "opacity 0.2s ease";
        listElement.style.opacity = "0.55";
        listElement.style.pointerEvents = "none";
    } else {
        // Show loading indicator only on initial empty state
        listElement.innerHTML = `<li><div class="text-center py-4 col-span-full"><i class="fas fa-spinner fa-spin"></i> Loading...</div></li>`;
    }

    // Pick the controls for the type
    const itemsPerPageSelect = document.getElementById(type === 'valid' ? "itemsPerPageSelect" : "invalidItemsPerPageSelect");
    const limit = itemsPerPageSelect ? parseInt(itemsPerPageSelect.value, 10) : 10;
    
    const searchInput = document.getElementById(type === 'valid' ? "keySearchInput" : "invalidKeySearchInput");
    const searchTerm = searchInput ? searchInput.value : '';

    const thresholdInput = document.getElementById(type === 'valid' ? "failCountThreshold" : "invalidFailCountThreshold");
    const failCountThreshold = thresholdInput ? (thresholdInput.value === '' ? null : parseInt(thresholdInput.value, 10)) : null;

    try {
        const buildQuery = (targetPage) => {
            const params = new URLSearchParams({
                page: targetPage,
                limit: limit,
                status: type,
            });
            if (searchTerm) {
                params.append('search', searchTerm);
            }
            if (failCountThreshold !== null && !isNaN(failCountThreshold)) {
                params.append('fail_count_threshold', failCountThreshold);
            }
            return params;
        };

        let data = await fetchAPI(`/api/keys?${buildQuery(page).toString()}`);

        // If deleting or resetting leaves the current page past the last one, go back to the last page
        if (page > 1 && data && data.total_pages > 0 && page > data.total_pages) {
            page = data.total_pages;
            data = await fetchAPI(`/api/keys?${buildQuery(page).toString()}`);
        }

        const resolvedPage = (data && data.current_page) || page;
        if (type === "valid") {
            validCurrentPage = resolvedPage;
        } else {
            invalidCurrentPage = resolvedPage;
        }

        const fragment = document.createDocumentFragment();
        const keys = (data && data.keys) || {};
        if (Object.keys(keys).length > 0) {
            Object.entries(keys).forEach(([key, fail_count]) => {
                const listItem = createKeyListItem(key, fail_count, type);
                if (previouslyCheckedKeys.has(key)) {
                    const cb = listItem.querySelector(".key-checkbox");
                    if (cb) cb.checked = true;
                    listItem.classList.add("selected");
                }
                if (previouslyRevealedKeys.has(key)) {
                    const keyTextEl = listItem.querySelector(".key-text");
                    const eyeBtn = listItem.querySelector('button[title="Show/Hide Key"]');
                    const eyeIcon = eyeBtn ? eyeBtn.querySelector("i") : null;
                    if (keyTextEl) keyTextEl.textContent = key;
                    if (eyeIcon) {
                        eyeIcon.classList.remove("fa-eye");
                        eyeIcon.classList.add("fa-eye-slash");
                    }
                    if (eyeBtn) eyeBtn.title = "Hide key";
                }
                fragment.appendChild(listItem);
            });
        } else {
            const emptyLi = document.createElement("li");
            emptyLi.className = "col-span-full";
            emptyLi.innerHTML = `<div class="text-center py-4 col-span-full">No keys found.</div>`;
            fragment.appendChild(emptyLi);
        }

        listElement.innerHTML = "";
        listElement.appendChild(fragment);

        // If the card is expanded with a fixed inline maxHeight, release it to fit the new list
        const keyContent = listElement.closest(".key-content");
        if (keyContent && !keyContent.classList.contains("collapsed") && keyContent.style.maxHeight) {
            keyContent.style.maxHeight = "";
        }

        setupPaginationControls(type, resolvedPage, (data && data.total_pages) || 1);
        updateBatchActions(type);

    } catch (error) {
        console.error(`Error fetching ${type} keys:`, error);
        if (!useSmoothTransition) {
            listElement.innerHTML = `<li><div class="text-center py-4 text-red-500 col-span-full">Error loading keys.</div></li>`;
        }
    } finally {
        listElement.style.opacity = "1";
        listElement.style.pointerEvents = "";
    }
}


/**
 * Creates a single key list item element.
 * @param {string} key The API key.
 * @param {number} fail_count The failure count for the key.
 * @param {string} type 'valid' or 'invalid'.
 * @returns {HTMLElement} The created list item element.
 */
function createKeyListItem(key, fail_count, type) {
    const li = document.createElement("li");
    li.className = `bg-white rounded-lg p-3 shadow-sm hover:shadow-md transition-all duration-300 border ${type === 'valid' ? 'hover:border-success-300' : 'hover:border-danger-300'} transform hover:-translate-y-1`;
    li.dataset.key = key;
    li.dataset.failCount = fail_count;

    const statusBadge = type === 'valid'
        ? `<span class="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-success-50 text-success-600"><i class="fas fa-check mr-1"></i> Valid</span>`
        : `<span class="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-danger-50 text-danger-600"><i class="fas fa-times mr-1"></i> Invalid</span>`;

    li.innerHTML = `
        <input type="checkbox" class="form-checkbox h-5 w-5 text-primary-600 border-gray-300 rounded focus:ring-primary-500 mt-1 key-checkbox" data-key-type="${type}" value="${esc(key)}">
        <div class="flex-grow">
            <div class="flex flex-col justify-between h-full gap-3">
                <div class="flex flex-wrap items-center gap-2">
                    ${statusBadge}
                    <div class="flex items-center gap-1">
                        <span class="key-text font-mono" data-full-key="${esc(key)}">${esc(key.substring(0, 4))}...${esc(key.substring(key.length - 4))}</span>
                        <button class="text-gray-500 hover:text-primary-600 transition-colors" onclick="toggleKeyVisibility(this)" title="Show/Hide Key">
                            <i class="fas fa-eye"></i>
                        </button>
                    </div>
                    <span class="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-amber-50 text-amber-600">
                        <i class="fas fa-exclamation-triangle mr-1"></i>
                        Failures: ${fail_count}
                    </span>
                </div>
                <div class="flex flex-wrap items-center gap-2">
                    <button class="flex items-center gap-1 bg-success-600 hover:bg-success-700 text-white px-2.5 py-1 rounded-lg text-xs font-medium transition-all duration-200" onclick="verifyKey('${esc(key)}', this)"><i class="fas fa-check-circle"></i> Verify</button>
                    <button class="flex items-center gap-1 bg-gray-500 hover:bg-gray-600 text-white px-2.5 py-1 rounded-lg text-xs font-medium transition-all duration-200" onclick="resetKeyFailCount('${esc(key)}', this)"><i class="fas fa-redo-alt"></i> Reset</button>
                    <button class="flex items-center gap-1 bg-blue-500 hover:bg-blue-600 text-white px-2.5 py-1 rounded-lg text-xs font-medium transition-all duration-200" onclick="copyKey('${esc(key)}')"><i class="fas fa-copy"></i> Copy</button>
                    <button class="flex items-center gap-1 bg-blue-600 hover:bg-blue-700 text-white px-2.5 py-1 rounded-lg text-xs font-medium transition-all duration-200" onclick="showKeyUsageDetails('${esc(key)}')"><i class="fas fa-chart-pie"></i> Details</button>
                    <button class="flex items-center gap-1 bg-red-800 hover:bg-red-900 text-white px-2.5 py-1 rounded-lg text-xs font-medium transition-all duration-200" onclick="showSingleKeyDeleteConfirmModal('${esc(key)}', this)"><i class="fas fa-trash-alt"></i> Delete</button>
                </div>
            </div>
        </div>
    `;
    return li;
}


/**
 * Sets up pagination controls.
 * @param {string} type 'valid' or 'invalid'
 * @param {number} currentPage Current page number
 * @param {number} totalPages Total number of pages
 */
function setupPaginationControls(type, currentPage, totalPages) {
    const controlsContainer = document.getElementById(`${type}PaginationControls`);
    if (!controlsContainer) return;

    controlsContainer.innerHTML = "";

    if (totalPages <= 1) return;

    // Previous Button
    const prevButton = document.createElement("button");
    prevButton.innerHTML = '<i class="fas fa-chevron-left"></i>';
    prevButton.className = `pagination-button px-3 py-1 rounded text-sm transition-colors duration-150 ease-in-out disabled:opacity-50 disabled:cursor-not-allowed`;
    prevButton.disabled = currentPage === 1;
    prevButton.onclick = () => fetchAndDisplayKeys(type, currentPage - 1);
    controlsContainer.appendChild(prevButton);

    // Page Number Buttons
    for (let i = 1; i <= totalPages; i++) {
        // Simple pagination for now, can be improved with ellipsis for many pages
        const pageButton = document.createElement("button");
        pageButton.textContent = i;
        pageButton.className = `pagination-button px-3 py-1 rounded text-sm transition-colors duration-150 ease-in-out ${i === currentPage ? 'active font-semibold' : ''}`;
        pageButton.onclick = () => fetchAndDisplayKeys(type, i);
        controlsContainer.appendChild(pageButton);
    }

    // Next Button
    const nextButton = document.createElement("button");
    nextButton.innerHTML = '<i class="fas fa-chevron-right"></i>';
    nextButton.className = `pagination-button px-3 py-1 rounded text-sm transition-colors duration-150 ease-in-out disabled:opacity-50 disabled:cursor-not-allowed`;
    nextButton.disabled = currentPage === totalPages;
    nextButton.onclick = () => fetchAndDisplayKeys(type, currentPage + 1);
    controlsContainer.appendChild(nextButton);
}
let allValidKeys = [];
  let allInvalidKeys = [];
  let filteredValidKeys = [];
  let itemsPerPage = 10; // Default
  let validCurrentPage = 1; // Also used by displayPage
  let invalidCurrentPage = 1; // Also used by displayPage
  
function initializeKeyPaginationAndSearch() {
    const debouncedFetchValidKeys = debounce(() => fetchAndDisplayKeys('valid', 1), 300);
    const debouncedFetchInvalidKeys = debounce(() => fetchAndDisplayKeys('invalid', 1), 300);

    // Search and filter controls for valid keys
    const searchInput = document.getElementById("keySearchInput");
    if (searchInput) {
        searchInput.addEventListener("input", debouncedFetchValidKeys);
    }

    const thresholdInput = document.getElementById("failCountThreshold");
    if (thresholdInput) {
        thresholdInput.addEventListener("input", debouncedFetchValidKeys);
    }
    
    const itemsPerPageSelect = document.getElementById("itemsPerPageSelect");
    if (itemsPerPageSelect) {
        itemsPerPageSelect.addEventListener("change", () => {
             fetchAndDisplayKeys('valid', 1);
        });
    }

    // Search and filter controls for invalid keys
    const invalidSearchInput = document.getElementById("invalidKeySearchInput");
    if (invalidSearchInput) {
        invalidSearchInput.addEventListener("input", debouncedFetchInvalidKeys);
    }

    const invalidThresholdInput = document.getElementById("invalidFailCountThreshold");
    if (invalidThresholdInput) {
        invalidThresholdInput.addEventListener("input", debouncedFetchInvalidKeys);
    }
    
    const invalidItemsPerPageSelect = document.getElementById("invalidItemsPerPageSelect");
    if (invalidItemsPerPageSelect) {
        invalidItemsPerPageSelect.addEventListener("change", () => {
             fetchAndDisplayKeys('invalid', 1);
        });
    }

    // Initial fetch
    fetchAndDisplayKeys('valid');
    fetchAndDisplayKeys('invalid');
}

function registerServiceWorker() {
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => {
      navigator.serviceWorker
        .register("/static/service-worker.js")
        .then((registration) => {
          console.log("ServiceWorker registration succeeded:", registration.scope);
        })
        .catch((error) => {
          console.log("ServiceWorker registration failed:", error);
        });
    });
  }
}

// Initialize the dropdown menu
function initializeDropdownMenu() {
  // Stop click propagation from the dropdown button
  const dropdownButton = document.getElementById('dropdownMenuButton');
  if (dropdownButton) {
    dropdownButton.addEventListener('click', (event) => {
      event.stopPropagation();
    });
  }
  
  // Stop click propagation inside the dropdown menu
  const dropdownMenu = document.getElementById('dropdownMenu');
  if (dropdownMenu) {
    dropdownMenu.addEventListener('click', (event) => {
      event.stopPropagation();
    });
  }
}

// --- Chart: API success/failure over time ---
let apiStatsChart = null;
let currentChartPeriod = '1h';
let lastChartDetailsCache = { period: null, details: null };

function buildChartConfig(labels, successData, failureData) {
  return {
    type: 'line',
    data: {
      labels,
      datasets: [
        {
          label: 'Success',
          data: successData,
          borderColor: 'rgba(16,185,129,1)', // emerald-500
          backgroundColor: 'rgba(16,185,129,0.15)',
          tension: 0.3,
          fill: true,
          pointRadius: 2,
        },
        {
          label: 'Failed',
          data: failureData,
          borderColor: 'rgba(239,68,68,1)', // red-500
          backgroundColor: 'rgba(239,68,68,0.15)',
          tension: 0.3,
          fill: true,
          pointRadius: 2,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { position: 'top' },
        tooltip: { mode: 'index', intersect: false },
      },
      interaction: { mode: 'nearest', axis: 'x', intersect: false },
      scales: {
        x: { title: { display: true, text: 'Time' } },
        y: { title: { display: true, text: 'Calls' }, beginAtZero: true, ticks: { precision: 0 } },
      },
    },
  };
}

async function fetchPeriodDetails(period) {
  // Uses backend endpoint /api/stats/details?period={period}
  return await fetchAPI(`/api/stats/details?period=${period}`);
}

function bucketizeDetails(period, details) {
  // details is expected to be an array of call records with fields: timestamp, status
  // Build buckets depending on period
  const timeZone = getStoredDisplayTimezone();
  const buckets = new Map();
  const addToBucket = (key, isSuccess, epochMs) => {
    if (!buckets.has(key)) {
      buckets.set(key, { success: 0, failure: 0, minEpochMs: epochMs });
    }
    const obj = buckets.get(key);
    if (epochMs < obj.minEpochMs) obj.minEpochMs = epochMs;
    if (isSuccess) obj.success += 1; else obj.failure += 1;
  };

  const toKeyAndEpoch = (ts) => {
    const parts = getTimePartsInZone(ts, timeZone);
    if (!parts) return null;
    const MM = String(parts.month).padStart(2, '0');
    const DD = String(parts.day).padStart(2, '0');
    const HH = String(parts.hour).padStart(2, '0');
    const mm = String(parts.minute).padStart(2, '0');
    const ss = String(parts.second).padStart(2, '0');
    let key;
    if (period === '1m') {
      key = `${mm}:${ss}`;
    } else if (period === '1h') {
      key = `${HH}:${mm}`;
    } else {
      key = `${MM}-${DD} ${HH}:00`;
    }
    return { key, epochMs: parts.epochMs };
  };

  (details || []).forEach((call) => {
    const parsed = toKeyAndEpoch(call.timestamp);
    if (!parsed) return;
    const isSuccess = call.status === 'success';
    addToBucket(parsed.key, isSuccess, parsed.epochMs);
  });

  // Sort by actual timestamp to avoid lexical misordering across midnight or new year
  const labels = Array.from(buckets.keys()).sort((a, b) => {
    const ea = buckets.get(a).minEpochMs;
    const eb = buckets.get(b).minEpochMs;
    if (ea !== eb) return ea - eb;
    return a.localeCompare(b);
  });
  const successData = labels.map(l => buckets.get(l).success);
  const failureData = labels.map(l => buckets.get(l).failure);
  return { labels, successData, failureData };
}

function applyChartData(period, details) {
  const canvas = document.getElementById('apiStatsChart');
  if (!canvas || typeof Chart === 'undefined') return;
  const { labels, successData, failureData } = bucketizeDetails(period, details || []);
  if (apiStatsChart) {
    apiStatsChart.data.labels = labels;
    apiStatsChart.data.datasets[0].data = successData;
    apiStatsChart.data.datasets[1].data = failureData;
    apiStatsChart.update();
  } else {
    const cfg = buildChartConfig(labels, successData, failureData);
    apiStatsChart = new Chart(canvas.getContext('2d'), cfg);
  }
}

async function renderApiChart(period = currentChartPeriod) {
  currentChartPeriod = period;
  const canvas = document.getElementById('apiStatsChart');
  if (!canvas || typeof Chart === 'undefined') return;
  try {
    const details = await fetchPeriodDetails(period);
    lastChartDetailsCache = { period, details: details || [] };
    applyChartData(period, lastChartDetailsCache.details);
  } catch (e) {
    console.error('Failed to render chart:', e);
  }
}

function rerenderChartForTimezoneChange() {
  if (lastChartDetailsCache.period === currentChartPeriod && Array.isArray(lastChartDetailsCache.details)) {
    applyChartData(currentChartPeriod, lastChartDetailsCache.details);
  } else {
    renderApiChart(currentChartPeriod);
  }
}

// --- Helpers for Attention Keys panel ---
// track current active status code tab
let currentStatus = 429;

function getLimit() {
  const el = document.getElementById('attentionLimitInput');
  const v = parseInt(el && el.value, 10);
  if (isNaN(v)) return 10;
  // clamp between 1 and 1000 to match input limits
  return Math.min(1000, Math.max(1, v));
}

async function fetchAndRenderAttentionKeys(statusCode = 429, limit = 10, options = {}) {
  const listEl = document.getElementById('attentionKeysList');
  if (!listEl) return;
  const previouslyCheckedKeys = new Set(getSelectedKeys('attention'));
  const useSmooth = Boolean(options && options.smooth) || listEl.children.length > 0;
  if (useSmooth) {
    listEl.style.transition = 'opacity 0.2s ease';
    listEl.style.opacity = '0.55';
    listEl.style.pointerEvents = 'none';
  }
  try {
    const data = await fetchAPI(`/api/stats/attention-keys?status_code=${statusCode}&limit=${limit}`);
    const fragment = document.createDocumentFragment();
    if (!data || (Array.isArray(data) && data.length === 0) || data.error) {
      const emptyLi = document.createElement('li');
      emptyLi.className = 'text-center text-gray-500 py-2';
      emptyLi.textContent = 'No keys need attention';
      fragment.appendChild(emptyLi);
      listEl.innerHTML = '';
      listEl.appendChild(fragment);
      updateBatchActions('attention');
      return;
    }
    data.forEach(item => {
      const li = document.createElement('li');
      li.className = 'flex items-center justify-between bg-white rounded border px-3 py-2';
      li.dataset.key = item.key || '';
      const masked = item.key ? `${item.key.substring(0,4)}...${item.key.substring(item.key.length-4)}` : 'N/A';
      const code = item.status_code ?? statusCode;
      li.innerHTML = `
        <div class="flex items-center gap-3">
          <input type="checkbox" class="form-checkbox h-4 w-4 text-primary-600 border-gray-300 rounded key-checkbox" value="${esc(item.key || '')}">
          <span class="font-mono text-sm">${esc(masked)}</span>
          <span class="text-xs bg-red-100 text-red-700 px-2 py-0.5 rounded">${esc(code)}: ${esc(item.count)}</span>
        </div>
        <div class="flex items-center gap-2">
          <button class="px-2 py-1 text-xs rounded bg-success-600 hover:bg-success-700 text-white" title="Verify this key">Verify</button>
          <button class="px-2 py-1 text-xs rounded bg-blue-600 hover:bg-blue-700 text-white" title="View 24-hour details">Details</button>
          <button class="px-2 py-1 text-xs rounded bg-blue-500 hover:bg-blue-600 text-white" title="Copy key">Copy</button>
          <button class="px-2 py-1 text-xs rounded bg-red-800 hover:bg-red-900 text-white" title="Delete this key">Delete</button>
        </div>`;
      const [verifyBtn, detailBtn, copyBtn, deleteBtn] = li.querySelectorAll('button');
      verifyBtn.addEventListener('click', (e) => { e.stopPropagation(); verifyKey(item.key, e.currentTarget); });
      detailBtn.addEventListener('click', (e) => { e.stopPropagation(); window.showKeyUsageDetails(item.key); });
      copyBtn.addEventListener('click', (e) => { e.stopPropagation(); copyKey(item.key); });
      deleteBtn.addEventListener('click', (e) => { e.stopPropagation(); showSingleKeyDeleteConfirmModal(item.key, e.currentTarget); });
      // Checkbox change updates batch actions
      const checkbox = li.querySelector('.key-checkbox');
      if (checkbox) {
        if (item.key && previouslyCheckedKeys.has(item.key)) {
          checkbox.checked = true;
          li.classList.add('selected');
        }
        checkbox.addEventListener('change', () => updateBatchActions('attention'));
      }
      fragment.appendChild(li);
    });
    listEl.innerHTML = '';
    listEl.appendChild(fragment);
    updateBatchActions('attention');
  } catch (e) {
    listEl.innerHTML = `<li class="text-center text-red-500 py-2">Failed to load: ${esc(e.message)}</li>`;
    updateBatchActions('attention');
  } finally {
    listEl.style.opacity = '1';
    listEl.style.pointerEvents = '';
  }
}

function initChartControls() {
  const btn1h = document.getElementById('chartBtn1h');
  const btn8h = document.getElementById('chartBtn8h');
  const btn24h = document.getElementById('chartBtn24h');
  const setActive = (activeBtn) => {
    [btn1h, btn8h, btn24h].forEach(btn => {
      if (!btn) return;
      if (btn === activeBtn) {
        btn.classList.remove('bg-gray-200');
        btn.classList.add('bg-primary-600','text-white');
      } else {
        btn.classList.add('bg-gray-200');
        btn.classList.remove('bg-primary-600','text-white');
      }
    });
  };

  if (btn1h) btn1h.addEventListener('click', async () => { setActive(btn1h); await renderApiChart('1h'); });
  if (btn8h) btn8h.addEventListener('click', async () => { setActive(btn8h); await renderApiChart('8h'); });
  if (btn24h) btn24h.addEventListener('click', async () => { setActive(btn24h); await renderApiChart('24h'); });

  // default period
  if (btn1h) setActive(btn1h);
  renderApiChart('1h');
}

function initAttentionKeysControls() {
  const btn429 = document.getElementById('attentionErr429');
  const btn403 = document.getElementById('attentionErr403');
  const btn400 = document.getElementById('attentionErr400');
  // Fix: also get the count input, so an undeclared variable does not break initialization
  const limitInput = document.getElementById('attentionLimitInput');
  const setActive = (activeBtn) => {
    [btn429, btn403, btn400].forEach(btn => {
      if (!btn) return;
      if (btn === activeBtn) {
        btn.classList.remove('bg-gray-200');
        btn.classList.add('bg-primary-600','text-white');
      } else {
        btn.classList.add('bg-gray-200');
        btn.classList.remove('bg-primary-600','text-white');
      }
    });
  };
  if (btn429) btn429.addEventListener('click', () => { setActive(btn429); currentStatus = 429; fetchAndRenderAttentionKeys(429, getLimit()); });
  if (btn403) btn403.addEventListener('click', () => { setActive(btn403); currentStatus = 403; fetchAndRenderAttentionKeys(403, getLimit()); });
  if (btn400) btn400.addEventListener('click', () => { setActive(btn400); currentStatus = 400; fetchAndRenderAttentionKeys(400, getLimit()); });
  // Custom query
  const input = document.getElementById('attentionErrCustom');
  const go = document.getElementById('attentionErrGo');
  const trigger = () => {
    if (!input) return;
    const val = parseInt(input.value, 10);
    if (!isNaN(val) && val >= 100 && val <= 599) {
      setActive(null);
      [btn429, btn403, btn400].forEach(btn=>{ if(btn){ btn.classList.add('bg-gray-200'); btn.classList.remove('bg-primary-600','text-white'); }});
      currentStatus = val;
      fetchAndRenderAttentionKeys(val, getLimit());
    } else {
      showNotification('Enter an HTTP status code from 100 to 599', 'warning');
    }
  };
  if (go) go.addEventListener('click', trigger);
  if (input) input.addEventListener('keydown', (e)=>{ if(e.key==='Enter'){ trigger(); }});

  // Refresh the current status code when the limit changes
  if (limitInput) limitInput.addEventListener('change', () => {
    fetchAndRenderAttentionKeys(currentStatus, getLimit());
  });

  if (btn429) setActive(btn429); // default active
}

// --- Display time zone selector and auto refresh control (persisted only in localStorage) ---
let isAutoRefreshEnabled = false;
let autoRefreshIntervalSeconds = 30;
let autoRefreshTimerId = null;
let lastAutoRefreshAt = 0;

function getStoredAutoRefreshEnabled() {
  try {
    return localStorage.getItem(AUTO_REFRESH_ENABLED_STORAGE_KEY) === "true";
  } catch (_) {
    return false;
  }
}

function setStoredAutoRefreshEnabled(enabled) {
  try {
    localStorage.setItem(AUTO_REFRESH_ENABLED_STORAGE_KEY, enabled ? "true" : "false");
  } catch (_) {}
}

function getStoredAutoRefreshInterval() {
  try {
    const raw = parseInt(localStorage.getItem(AUTO_REFRESH_INTERVAL_STORAGE_KEY), 10);
    if (ALLOWED_AUTO_REFRESH_INTERVALS.includes(raw)) {
      return raw;
    }
  } catch (_) {}
  return 30;
}

function setStoredAutoRefreshInterval(seconds) {
  try {
    localStorage.setItem(AUTO_REFRESH_INTERVAL_STORAGE_KEY, String(seconds));
  } catch (_) {}
}

function updateAutoRefreshUI() {
  const btn = document.getElementById("autoRefreshToggleBtn");
  if (!btn) return;
  if (isAutoRefreshEnabled) {
    btn.classList.add("is-active");
    btn.setAttribute("aria-pressed", "true");
    btn.title = `Auto refresh: on (every ${autoRefreshIntervalSeconds} seconds, click to turn off)`;
  } else {
    btn.classList.remove("is-active");
    btn.setAttribute("aria-pressed", "false");
    btn.title = "Auto refresh: off (click to turn on)";
  }
}

function clearAutoRefreshTimer() {
  if (autoRefreshTimerId !== null) {
    clearTimeout(autoRefreshTimerId);
    autoRefreshTimerId = null;
  }
}

function scheduleNextAutoRefresh(delayMs = autoRefreshIntervalSeconds * 1000) {
  clearAutoRefreshTimer();
  if (!isAutoRefreshEnabled) return;
  if (typeof document !== "undefined" && document.visibilityState === "hidden") {
    return;
  }
  autoRefreshTimerId = setTimeout(runAutoRefreshTick, Math.max(0, delayMs));
}

async function runAutoRefreshTick() {
  autoRefreshTimerId = null;
  if (!isAutoRefreshEnabled) return;
  if (typeof document !== "undefined" && document.visibilityState === "hidden") {
    return;
  }

  const btn = document.getElementById("autoRefreshToggleBtn");
  const icon = btn ? btn.querySelector(".auto-refresh-icon") : null;
  if (icon) icon.classList.add("animate-spin");

  try {
    await refreshDashboardData({ notify: false });
    lastAutoRefreshAt = Date.now();
  } finally {
    if (icon) icon.classList.remove("animate-spin");
    if (isAutoRefreshEnabled) {
      scheduleNextAutoRefresh();
    }
  }
}

function toggleAutoRefresh() {
  isAutoRefreshEnabled = !isAutoRefreshEnabled;
  setStoredAutoRefreshEnabled(isAutoRefreshEnabled);
  updateAutoRefreshUI();

  if (isAutoRefreshEnabled) {
    lastAutoRefreshAt = Date.now();
    scheduleNextAutoRefresh();
    showNotification(`Auto refresh turned on (every ${autoRefreshIntervalSeconds} seconds)`, "success");
  } else {
    clearAutoRefreshTimer();
    showNotification("Auto refresh turned off", "info");
  }
}

function initAutoRefreshControls() {
  isAutoRefreshEnabled = getStoredAutoRefreshEnabled();
  autoRefreshIntervalSeconds = getStoredAutoRefreshInterval();

  const intervalSelect = document.getElementById("autoRefreshIntervalSelect");
  if (intervalSelect) {
    intervalSelect.value = String(autoRefreshIntervalSeconds);
    intervalSelect.addEventListener("change", () => {
      const nextInterval = parseInt(intervalSelect.value, 10);
      if (ALLOWED_AUTO_REFRESH_INTERVALS.includes(nextInterval)) {
        autoRefreshIntervalSeconds = nextInterval;
        setStoredAutoRefreshInterval(nextInterval);
        updateAutoRefreshUI();
        if (isAutoRefreshEnabled) {
          scheduleNextAutoRefresh();
          showNotification(`Auto refresh interval changed to ${nextInterval} seconds`, "info");
        }
      }
    });
  }

  updateAutoRefreshUI();

  if (isAutoRefreshEnabled) {
    lastAutoRefreshAt = Date.now();
    scheduleNextAutoRefresh();
  }

  if (typeof document !== "undefined") {
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "hidden") {
        clearAutoRefreshTimer();
      } else if (isAutoRefreshEnabled) {
        const elapsed = Date.now() - lastAutoRefreshAt;
        const intervalMs = autoRefreshIntervalSeconds * 1000;
        if (elapsed >= intervalMs) {
          runAutoRefreshTick();
        } else {
          scheduleNextAutoRefresh(intervalMs - elapsed);
        }
      }
    });
  }
}

function initTimezoneSelector() {
  const tzSelect = document.getElementById("timezoneSelect");
  if (!tzSelect) return;

  const autoOption = tzSelect.querySelector('option[value="auto"]');
  if (autoOption) {
    autoOption.textContent = `Auto (follow browser · ${getBrowserOffsetLabel()})`;
  }

  const stored = getStoredDisplayTimezone();
  const hasOption = Array.from(tzSelect.options).some((opt) => opt.value === stored);
  const initialValue = hasOption ? stored : "auto";
  if (!hasOption && stored !== "auto") {
    setStoredDisplayTimezone("auto");
  }
  tzSelect.value = initialValue;

  tzSelect.addEventListener("change", () => {
    const selected = tzSelect.value || "auto";
    setStoredDisplayTimezone(selected);
    rerenderChartForTimezoneChange();
    if (typeof rerenderOpenApiCallDetailsModal === "function") {
      rerenderOpenApiCallDetailsModal();
    }
    if (typeof activeKeyUsageRerenderFn === "function") {
      activeKeyUsageRerenderFn();
    }
  });
}

// Initialization
document.addEventListener("DOMContentLoaded", () => {
  initTimezoneSelector(); // Initialize the browser local time zone selector (top left)
  initAutoRefreshControls(); // Initialize the auto refresh toggle and interval (top right)
  initializePageAnimationsAndEffects();
  initializeSectionToggleListeners();
  initializeKeyFilterControls();
  initializeGlobalBatchVerificationHandlers();
  initializeKeySelectionListeners();
  initializeKeyPaginationAndSearch(); // This will also handle initial display
  registerServiceWorker();
  initializeDropdownMenu(); // Initialize the dropdown menu
  initChartControls(); // Initialize the chart and time range switching
  initAttentionKeysControls(); // Initialize the error code switching for keys needing attention
  fetchAndRenderAttentionKeys(429, 10); // Render 429 with a count of 10 by default

  // Initial batch actions update might be needed if not covered by displayPage
  // updateBatchActions('valid');
  // updateBatchActions('invalid');
});

// --- Added: key deletion features ---

// New version: show the single key delete confirmation modal
function showSingleKeyDeleteConfirmModal(key, button) {
  const modalElement = document.getElementById("singleKeyDeleteConfirmModal");
  const titleElement = document.getElementById(
    "singleKeyDeleteConfirmModalTitle"
  );
  const messageElement = document.getElementById(
    "singleKeyDeleteConfirmModalMessage"
  );
  const confirmButton = document.getElementById("confirmSingleKeyDeleteBtn");

  const keyDisplay =
    key.substring(0, 4) + "..." + key.substring(key.length - 4);
  titleElement.textContent = "Confirm key deletion";
  messageElement.innerHTML = `Delete key <span class="font-mono text-amber-300 font-semibold">${esc(keyDisplay)}</span>?<br>This cannot be undone.`;

  // Remove the old listener and reattach so the key and button arguments are current
  const newConfirmButton = confirmButton.cloneNode(true);
  confirmButton.parentNode.replaceChild(newConfirmButton, confirmButton);

  newConfirmButton.onclick = () => executeSingleKeyDelete(key, button);

  modalElement.classList.remove("hidden");
}

// New version: close the single key delete confirmation modal
function closeSingleKeyDeleteConfirmModal() {
  document
    .getElementById("singleKeyDeleteConfirmModal")
    .classList.add("hidden");
}

// New version: delete a single key
async function executeSingleKeyDelete(key, button) {
  closeSingleKeyDeleteConfirmModal();

  button.disabled = true;
  const originalHtml = button.innerHTML;
  // Use a font icon for consistency
  button.innerHTML = '<i class="fas fa-spinner fa-spin mr-1"></i>Deleting';

  try {
    const response = await fetchAPI(`/api/config/keys/${key}`, {
      method: "DELETE",
    });

    if (response.success) {
      // Use resultModal and make sure it refreshes
      showResultModal(true, response.message || "Key deleted", true);
    } else {
      // Use resultModal without refreshing on failure so the user can see the error
      showResultModal(false, response.message || "Failed to delete key", false);
      button.innerHTML = originalHtml;
      button.disabled = false;
    }
  } catch (error) {
    console.error("Delete key API request failed:", error);
    showResultModal(false, `Delete key request failed: ${error.message}`, false);
    button.innerHTML = originalHtml;
    button.disabled = false;
  }
}

// Show the batch delete confirmation modal
function showDeleteConfirmationModal(type, event) {
  if (event) {
    event.stopPropagation();
  }
  const modalElement = document.getElementById("deleteConfirmModal");
  const titleElement = document.getElementById("deleteConfirmModalTitle");
  const messageElement = document.getElementById("deleteConfirmModalMessage");
  const confirmButton = document.getElementById("confirmDeleteBtn");

  const selectedKeys = getSelectedKeys(type);
  const count = selectedKeys.length;

  titleElement.textContent = "Confirm batch deletion";
  if (count > 0) {
    messageElement.textContent = `Delete the ${count} selected ${
      type === "valid" ? "valid" : "invalid"
    } keys? This cannot be undone.`;
    confirmButton.disabled = false;
  } else {
    // Should not happen, since the batch delete button is disabled when nothing is selected
    messageElement.textContent = `First select the ${
      type === "valid" ? "valid" : "invalid"
    } keys to delete.`;
    confirmButton.disabled = true;
  }

  confirmButton.onclick = () => executeDeleteSelectedKeys(type);
  modalElement.classList.remove("hidden");
}

// Close the batch delete confirmation modal
function closeDeleteConfirmationModal() {
  document.getElementById("deleteConfirmModal").classList.add("hidden");
}

// Run the batch deletion
async function executeDeleteSelectedKeys(type) {
  closeDeleteConfirmationModal();

  const selectedKeys = getSelectedKeys(type);
  if (selectedKeys.length === 0) {
    showNotification("No keys selected to delete", "warning");
    return;
  }

  // Find the batch delete button and show a loading state (assumed to be the last button in batchActions for the type)
  const batchActionsDiv = document.getElementById(`${type}BatchActions`);
  const deleteButton = batchActionsDiv
    ? batchActionsDiv.querySelector("button.bg-red-600")
    : null;

  let originalDeleteBtnHtml = "";
  if (deleteButton) {
    originalDeleteBtnHtml = deleteButton.innerHTML;
    deleteButton.disabled = true;
    deleteButton.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Deleting';
  }

  try {
    const response = await fetchAPI("/api/config/keys/delete-selected", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ keys: selectedKeys }),
    });

    if (response.success) {
      // Use resultModal to show a more detailed result
      const message =
        response.message ||
        `Deleted ${response.deleted_count || selectedKeys.length} keys.`;
      showResultModal(true, message, true); // true means success, then message, then true to refresh on close
    } else {
      showResultModal(false, response.message || "Failed to delete keys", true); // false means failure, then message, then true to refresh on close
    }
  } catch (error) {
    console.error("Batch delete API request failed:", error);
    showResultModal(false, `Batch delete request failed: ${error.message}`, true);
  } finally {
    // The page refreshes when resultModal closes, so the button usually need not be restored here.
    // Without a refresh, the button state would need restoring:
    // if (deleteButton && (!document.getElementById("resultModal") || document.getElementById("resultModal").classList.contains("hidden") || document.getElementById("resultModalTitle").textContent.includes("failed"))) {
    //   deleteButton.innerHTML = originalDeleteBtnHtml;
    //   // The disabled state is handled in updateBatchActions, or reset by the page refresh
    // }
  }
}

// --- End: key deletion features ---

function toggleKeyVisibility(button) {
  const keyContainer = button.closest(".flex.items-center.gap-1");
  const keyTextSpan = keyContainer.querySelector(".key-text");
  const eyeIcon = button.querySelector("i");
  const fullKey = keyTextSpan.dataset.fullKey;
  const maskedKey =
    fullKey.substring(0, 4) + "..." + fullKey.substring(fullKey.length - 4);

  if (keyTextSpan.textContent === maskedKey) {
    keyTextSpan.textContent = fullKey;
    eyeIcon.classList.remove("fa-eye");
    eyeIcon.classList.add("fa-eye-slash");
    button.title = "Hide key";
  } else {
    keyTextSpan.textContent = maskedKey;
    eyeIcon.classList.remove("fa-eye-slash");
    eyeIcon.classList.add("fa-eye");
    button.title = "Show key";
  }
}

// --- API call details modal logic ---

let lastApiCallDetailsViewState = null;

function rerenderOpenApiCallDetailsModal() {
  const modal = document.getElementById("apiCallDetailsModal");
  const contentArea = document.getElementById("apiCallDetailsContent");
  if (!modal || modal.classList.contains("hidden") || !contentArea || !lastApiCallDetailsViewState) {
    return;
  }
  const { data, totalCalls, successCalls, failureCalls } = lastApiCallDetailsViewState;
  renderApiCallDetails(data, contentArea, totalCalls, successCalls, failureCalls);
}

// Show the API call details modal
async function showApiCallDetails(
  period,
  totalCalls,
  successCalls,
  failureCalls
) {
  const modal = document.getElementById("apiCallDetailsModal");
  const contentArea = document.getElementById("apiCallDetailsContent");
  const titleElement = document.getElementById("apiCallDetailsModalTitle");

  if (!modal || !contentArea || !titleElement) {
    console.error("API call details modal element not found");
    showNotification("Cannot show details, page element missing", "error");
    return;
  }

  // Set the title
  let periodText = "";
  switch (period) {
    case "1m":
      periodText = "Last 1 minute";
      break;
    case "1h":
      periodText = "Last 1 hour";
      break;
    case "24h":
      periodText = "Last 24 hours";
      break;
    case "today":
      periodText = "Calls today";
      break;
    default:
      periodText = "Selected period";
  }
  titleElement.textContent = `${periodText} API call details`;

  // Show the modal and set the loading state
  modal.classList.remove("hidden");
  contentArea.innerHTML = `
        <div class="text-center py-10">
             <i class="fas fa-spinner fa-spin text-primary-600 text-3xl"></i>
             <p class="text-gray-500 mt-2">Loading...</p>
        </div>`;

  try {
    const data = await fetchAPI(`/api/stats/details?period=${period}`);
    const resolvedData = data || [];
    lastApiCallDetailsViewState = {
      data: resolvedData,
      totalCalls,
      successCalls,
      failureCalls,
    };
    renderApiCallDetails(
      resolvedData,
      contentArea,
      totalCalls,
      successCalls,
      failureCalls
    );
  } catch (apiError) {
    lastApiCallDetailsViewState = null;
    console.error("Failed to fetch API call details:", apiError);
    contentArea.innerHTML = `
            <div class="text-center py-10 text-danger-500">
                <i class="fas fa-exclamation-triangle text-3xl"></i>
                <p class="mt-2">Failed to load: ${esc(apiError.message)}</p>
            </div>`;
  }
}

// Fetch and show error log details (by log ID)
async function fetchAndShowErrorDetail(logId) {
  try {
    const detail = await fetchAPI(`/api/logs/errors/${logId}/details`);
    if (!detail) {
      showResultModal(false, `Log not found: ${logId}`, false);
      return;
    }
    const container = document.createElement('div');
    container.className = 'space-y-3 text-sm';
    const basic = document.createElement('div');
    basic.innerHTML = `
      <div><span class="font-semibold">Key:</span> ${detail.gemini_key ? detail.gemini_key.substring(0,4)+'...'+detail.gemini_key.slice(-4) : 'N/A'}</div>
      <div><span class="font-semibold">Model:</span> ${esc(detail.model_name || 'N/A')}</div>
      <div><span class="font-semibold">Time:</span> ${formatDateTime(detail.request_time)}</div>
      <div><span class="font-semibold">Error type:</span> ${esc(detail.error_type || 'N/A')}</div>
    `;
    const codeBlock = document.createElement('pre');
    codeBlock.className = 'bg-red-50 border border-red-200 rounded p-3 whitespace-pre-wrap break-words text-red-700';
    codeBlock.textContent = detail.error_log || 'No error log content';
    const reqBlock = document.createElement('pre');
    reqBlock.className = 'bg-gray-50 border border-gray-200 rounded p-3 whitespace-pre-wrap break-words';
    reqBlock.textContent = detail.request_msg || '';
    container.appendChild(basic);
    container.appendChild(codeBlock);
    if (detail.request_msg) container.appendChild(reqBlock);
    showResultModal(false, container, false);
  } catch (e) {
    showResultModal(false, `Failed to load log details: ${e.message}`, false);
  }
}

// Added: look up and show error log details by key, status code and time window (±100 seconds)
async function fetchAndShowErrorDetailByInfo(geminiKey, statusCode, timestampISO) {
  try {
    if (!geminiKey || !timestampISO) {
      showResultModal(false, 'Missing required parameters, cannot look up error details', false);
      return;
    }
    const params = new URLSearchParams();
    params.set('gemini_key', geminiKey);
    params.set('timestamp', timestampISO);
    if (statusCode !== null && statusCode !== undefined) {
      params.set('status_code', String(statusCode));
    }
    params.set('window_seconds', '100');
    const detail = await fetchAPI(`/api/logs/errors/lookup?${params.toString()}`);
    if (!detail) {
      showResultModal(false, 'No matching error log found', false);
      return;
    }
    const container = document.createElement('div');
    container.className = 'space-y-3 text-sm';
    const basic = document.createElement('div');
    basic.innerHTML = `
      <div><span class="font-semibold">Key:</span> ${detail.gemini_key ? detail.gemini_key.substring(0,4)+'...'+detail.gemini_key.slice(-4) : 'N/A'}</div>
      <div><span class="font-semibold">Model:</span> ${esc(detail.model_name || 'N/A')}</div>
      <div><span class="font-semibold">Time:</span> ${formatDateTime(detail.request_time)}</div>
      <div><span class="font-semibold">Error code:</span> ${detail.error_code ?? 'N/A'}</div>
      <div><span class="font-semibold">Error type:</span> ${esc(detail.error_type || 'N/A')}</div>
    `;
    const codeBlock = document.createElement('pre');
    codeBlock.className = 'bg-red-50 border border-red-200 rounded p-3 whitespace-pre-wrap break-words text-red-700';
    codeBlock.textContent = detail.error_log || 'No error log content';
    const reqBlock = document.createElement('pre');
    reqBlock.className = 'bg-gray-50 border border-gray-200 rounded p-3 whitespace-pre-wrap break-words';
    reqBlock.textContent = detail.request_msg || '';
    container.appendChild(basic);
    container.appendChild(codeBlock);
    if (detail.request_msg) container.appendChild(reqBlock);
    showResultModal(false, container, false);
  } catch (e) {
    showResultModal(false, `Failed to load log details: ${e.message}`, false);
  }
}

// Added: progressively stream success log details over one connection by key, status code and time window (±100 seconds)
async function fetchAndShowSuccessDetailByInfo(geminiKey, statusCode, timestampISO) {
  // 1. Abort any earlier unfinished request
  if (currentSuccessDetailAbortController) {
    try {
      currentSuccessDetailAbortController.abort();
    } catch (_) {}
  }
  currentSuccessDetailAbortController = new AbortController();
  const currentSignal = currentSuccessDetailAbortController.signal;

  try {
    if (!geminiKey || !timestampISO) {
      showResultModal(false, "Missing required parameters, cannot look up success details", false);
      return;
    }

    const params = new URLSearchParams();
    params.set("gemini_key", geminiKey);
    params.set("timestamp", timestampISO);
    if (statusCode !== null && statusCode !== undefined) {
      params.set("status_code", String(statusCode));
    }
    params.set("window_seconds", "100");

    // Start the streaming request
    const response = await fetch(
      `/api/logs/success/lookup-stream?${params.toString()}`,
      {
        signal: currentSignal,
        headers: {
          Accept: "text/event-stream",
        },
      }
    );

    if (!response.ok) {
      if (response.status === 404) {
        showResultModal(
          false,
          "No matching success details found (only the latest 300 are kept)",
          false
        );
        return;
      }
      throw new Error(`HTTP ${response.status}`);
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";

    // UI DOM containers and elements
    let container = null;
    let responsePre = null;
    let requestPre = null;
    let responseCopyBtn = null;
    let requestCopyBtn = null;

    let accumulatedResponse = "";
    let accumulatedRequest = "";

    // Helper: create a code block with a copy button
    const createCodeSection = (title, bgColorClass, initialHint) => {
      const section = document.createElement("div");
      section.className = "space-y-1.5";

      const header = document.createElement("div");
      header.className = "flex items-center justify-between";
      header.innerHTML = `<span class="font-semibold text-gray-700 dark:text-gray-300">${title}</span>`;

      const copyBtn = document.createElement("button");
      copyBtn.className =
        "px-2 py-0.5 text-xs rounded bg-gray-200 dark:bg-gray-700 text-gray-400 cursor-not-allowed transition-colors flex items-center gap-1";
      copyBtn.innerHTML = '<i class="far fa-copy"></i> Copy';
      copyBtn.disabled = true;

      header.appendChild(copyBtn);
      section.appendChild(header);

      const pre = document.createElement("pre");
      pre.className = `${bgColorClass} border rounded-lg p-3 text-xs max-h-60 overflow-y-auto whitespace-pre-wrap break-words font-mono`;
      pre.innerHTML = initialHint;
      section.appendChild(pre);

      return { section, pre, copyBtn };
    };

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const parts = buffer.split("\n\n");
      buffer = parts.pop(); // Incomplete segments stay in buffer

      for (const block of parts) {
        if (!block.trim()) continue;

        let eventType = "message";
        let eventData = "";

        const lines = block.split("\n");
        for (const line of lines) {
          if (line.startsWith("event:")) {
            eventType = line.substring(6).trim();
          } else if (line.startsWith("data:")) {
            eventData = line.substring(5).trim();
          }
        }

        // 1. Meta event: open the modal right away and show metadata
        if (eventType === "meta") {
          let meta = {};
          try {
            meta = JSON.parse(eventData);
          } catch (_) {}

          container = document.createElement("div");
          container.className =
            "space-y-4 text-sm text-left max-h-[70vh] overflow-y-auto pr-1";

          // Basic info card
          const basic = document.createElement("div");
          basic.className =
            "bg-gray-50 dark:bg-gray-800 p-3 rounded-lg border border-gray-200 dark:border-gray-700 grid grid-cols-2 gap-2 text-xs";
          basic.innerHTML = `
            <div><span class="font-semibold text-gray-600 dark:text-gray-300">Key:</span> <span class="font-mono text-gray-800 dark:text-gray-200">${
              meta.api_key
                ? meta.api_key.substring(0, 4) +
                  "..." +
                  meta.api_key.slice(-4)
                : "N/A"
            }</span></div>
            <div><span class="font-semibold text-gray-600 dark:text-gray-300">Model:</span> <span class="text-gray-800 dark:text-gray-200">${
              esc(meta.model_name || "N/A")
            }</span></div>
            <div><span class="font-semibold text-gray-600 dark:text-gray-300">Time:</span> <span class="text-gray-800 dark:text-gray-200">${formatDateTime(
              meta.request_time
            )}</span></div>
            <div><span class="font-semibold text-gray-600 dark:text-gray-300">Duration:</span> <span class="text-gray-800 dark:text-gray-200">${
              meta.latency_ms != null ? meta.latency_ms + " ms" : "N/A"
            }</span></div>
          `;
          container.appendChild(basic);

          // Response body area (initial loading skeleton)
          const respSection = createCodeSection(
            "Full response body",
            "bg-green-50/50 border-green-200 dark:bg-gray-900 dark:border-green-800 text-gray-800 dark:text-gray-200",
            '<span class="text-emerald-600 animate-pulse flex items-center gap-2"><i class="fas fa-spinner fa-spin"></i> Receiving response body first...</span>'
          );
          responsePre = respSection.pre;
          responseCopyBtn = respSection.copyBtn;
          container.appendChild(respSection.section);

          // Request body area (initially queued)
          const reqSection = createCodeSection(
            "Full request body",
            "bg-gray-50 border-gray-200 dark:bg-gray-900 dark:border-gray-700 text-gray-800 dark:text-gray-200",
            '<span class="text-gray-400 italic flex items-center gap-1.5"><i class="fas fa-clock"></i> Waiting for the response body to finish...</span>'
          );
          requestPre = reqSection.pre;
          requestCopyBtn = reqSection.copyBtn;
          container.appendChild(reqSection.section);

          // Open the modal right away
          showResultModal(true, container, false);
          const titleElement = document.getElementById("resultModalTitle");
          if (titleElement) titleElement.textContent = "API request success details";
        }

        // 2. Response body stream chunk
        else if (eventType === "response_chunk") {
          try {
            const dataObj = JSON.parse(eventData);
            if (responsePre) {
              if (!accumulatedResponse) {
                responsePre.textContent = ""; // Clear the waiting message
              }
              accumulatedResponse += dataObj.chunk || "";
              responsePre.textContent = accumulatedResponse;
            }
          } catch (_) {}
        }

        // 3. Response body fully received
        else if (eventType === "response_end") {
          if (responsePre && !accumulatedResponse) {
            responsePre.textContent = "No response body data";
          }
          if (responseCopyBtn && accumulatedResponse) {
            responseCopyBtn.disabled = false;
            responseCopyBtn.className =
              "px-2 py-0.5 text-xs rounded bg-gray-200 hover:bg-gray-300 dark:bg-gray-700 dark:hover:bg-gray-600 text-gray-700 dark:text-gray-200 transition-colors flex items-center gap-1 cursor-pointer";
            responseCopyBtn.onclick = () => {
              navigator.clipboard.writeText(accumulatedResponse).then(() => {
                responseCopyBtn.innerHTML =
                  '<i class="fas fa-check text-green-500"></i> Copied';
                setTimeout(() => {
                  responseCopyBtn.innerHTML =
                    '<i class="far fa-copy"></i> Copy';
                }, 2000);
              });
            };
          }
          // Switch the request body status to receiving
          if (requestPre && !accumulatedRequest) {
            requestPre.innerHTML =
              '<span class="text-blue-600 animate-pulse flex items-center gap-2"><i class="fas fa-spinner fa-spin"></i> Receiving request body...</span>';
          }
        }

        // 4. Request body stream chunk
        else if (eventType === "request_chunk") {
          try {
            const dataObj = JSON.parse(eventData);
            if (requestPre) {
              if (!accumulatedRequest) {
                requestPre.textContent = ""; // Clear the waiting message
              }
              accumulatedRequest += dataObj.chunk || "";
              requestPre.textContent = accumulatedRequest;
            }
          } catch (_) {}
        }

        // 5. Request body fully received
        else if (eventType === "request_end") {
          if (requestPre && !accumulatedRequest) {
            requestPre.textContent = "No request body data";
          }
          if (requestCopyBtn && accumulatedRequest) {
            requestCopyBtn.disabled = false;
            requestCopyBtn.className =
              "px-2 py-0.5 text-xs rounded bg-gray-200 hover:bg-gray-300 dark:bg-gray-700 dark:hover:bg-gray-600 text-gray-700 dark:text-gray-200 transition-colors flex items-center gap-1 cursor-pointer";
            requestCopyBtn.onclick = () => {
              navigator.clipboard.writeText(accumulatedRequest).then(() => {
                requestCopyBtn.innerHTML =
                  '<i class="fas fa-check text-green-500"></i> Copied';
                setTimeout(() => {
                  requestCopyBtn.innerHTML =
                    '<i class="far fa-copy"></i> Copy';
                }, 2000);
              });
            };
          }
        }
      }
    }
  } catch (e) {
    if (e.name === "AbortError") {
      // Silent abort from closing or retriggering, no error popup
      return;
    }
    showResultModal(false, `Failed to load success details: ${e.message}`, false);
  } finally {
    currentSuccessDetailAbortController = null;
  }
}

// Close the API call details modal
function closeApiCallDetailsModal() {
  lastApiCallDetailsViewState = null;
  const modal = document.getElementById("apiCallDetailsModal");
  if (modal) {
    modal.classList.add("hidden");
  }
}

// Render API call details into the modal
function renderApiCallDetails(
  data,
  container,
  totalCalls,
  successCalls,
  failureCalls
) {
  let summaryHtml = "";
  // Show the overview only when these statistics are provided
  if (
    totalCalls !== undefined &&
    successCalls !== undefined &&
    failureCalls !== undefined
  ) {
    const total = Number(totalCalls) || 0;
    const succ = Number(successCalls) || 0;
    const fail = Number(failureCalls) || 0;
    const denom = total > 0 ? total : succ + fail;
    const succRate = denom > 0 ? ((succ / denom) * 100).toFixed(1) : '0.0';
    const failRate = denom > 0 ? ((fail / denom) * 100).toFixed(1) : '0.0';

    summaryHtml = `
        <div class="mb-4">
          <table class="min-w-full divide-y divide-gray-200 dark:divide-gray-700 rounded-lg overflow-hidden">
            <thead class="bg-gray-50 dark:bg-gray-700/50">
              <tr>
                <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-300 uppercase tracking-wider">Total</th>
                <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-300 uppercase tracking-wider">Success</th>
                <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-300 uppercase tracking-wider">Failed</th>
                <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-300 uppercase tracking-wider">Success rate</th>
              </tr>
            </thead>
            <tbody class="bg-white dark:bg-gray-800">
              <tr>
                <td class="px-4 py-2 whitespace-nowrap text-sm font-bold text-primary-600 dark:text-primary-400">${totalCalls}</td>
                <td class="px-4 py-2 whitespace-nowrap text-sm font-bold text-success-600 dark:text-success-400">${successCalls}</td>
                <td class="px-4 py-2 whitespace-nowrap text-sm font-bold text-danger-600 dark:text-danger-400">${failureCalls}</td>
                <td class="px-4 py-2 whitespace-nowrap text-sm font-bold text-success-600 dark:text-success-400">${succRate}%</td>
              </tr>
            </tbody>
          </table>
        </div>
    `;
  }

  if (!data || data.length === 0) {
    container.innerHTML =
      summaryHtml +
      `
            <div class="text-center py-10 text-gray-500 dark:text-gray-400">
                <i class="fas fa-info-circle text-3xl"></i>
                <p class="mt-2">No API calls in this period.</p>
            </div>`;
    return;
  }

  // Create the table
  let tableHtml = `
        <table class="min-w-full divide-y divide-gray-200 dark:divide-gray-700">
            <thead class="bg-gray-50 dark:bg-gray-700/50">
                <tr>
                    <th scope="col" class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-300 uppercase tracking-wider">Time</th>
                    <th scope="col" class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-300 uppercase tracking-wider">Key (partial)</th>
                    <th scope="col" class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-300 uppercase tracking-wider">Model</th>
                    <th scope="col" class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-300 uppercase tracking-wider">Status code</th>
                    <th scope="col" class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-300 uppercase tracking-wider">Duration (ms)</th>
                    <th scope="col" class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-300 uppercase tracking-wider">Status</th>
                    <th scope="col" class="px-4 py-2 text-left text-xs font-medium text-gray-500 dark:text-gray-300 uppercase tracking-wider">Details</th>
                </tr>
            </thead>
            <tbody class="bg-white dark:bg-gray-800 divide-y divide-gray-200 dark:divide-gray-700">
    `;

  // Fill the table rows
  data.forEach((call) => {
    const timestamp = formatDateTime(call.timestamp);
    const keyDisplay = call.key
      ? `${call.key.substring(0, 4)}...${call.key.substring(
          call.key.length - 4
        )}`
      : "N/A";
    const statusClass =
      call.status === "success"
        ? "text-success-600 dark:text-success-400"
        : "text-danger-600 dark:text-danger-400";
    const statusIcon =
      call.status === "success" ? "fa-check-circle" : "fa-times-circle";

const detailsBtn =
      call.status === "failure"
        ? `<button class="px-2 py-1 rounded bg-red-100 hover:bg-red-200 text-red-700 text-xs" onclick="fetchAndShowErrorDetailByInfo('${esc(call.key)}', ${call.status_code ?? 'null'}, '${esc(call.timestamp)}')">
             <i class="fas fa-info-circle mr-1"></i>Details
           </button>`
        : (call.has_detail
          ? `<button class="px-2 py-1 rounded bg-green-100 hover:bg-green-200 text-green-700 text-xs" onclick="fetchAndShowSuccessDetailByInfo('${esc(call.key)}', ${call.status_code ?? '200'}, '${esc(call.timestamp)}')">
               <i class="fas fa-info-circle mr-1"></i>Details
             </button>`
          : "-");

    tableHtml += `
            <tr class="hover:bg-gray-50 dark:hover:bg-gray-700/30">
                <td class="px-4 py-2 whitespace-nowrap text-sm text-gray-700 dark:text-gray-300">${timestamp}</td>
                <td class="px-4 py-2 whitespace-nowrap text-sm text-gray-500 dark:text-gray-400 font-mono">${esc(keyDisplay)}</td>
                <td class="px-4 py-2 whitespace-nowrap text-sm text-gray-500 dark:text-gray-400">${esc(call.model || "N/A")}</td>
                <td class="px-4 py-2 whitespace-nowrap text-sm text-gray-500 dark:text-gray-400">${esc(call.status_code ?? "-")}</td>
                <td class="px-4 py-2 whitespace-nowrap text-sm text-gray-500 dark:text-gray-400">${call.latency_ms ?? "-"}</td>
                <td class="px-4 py-2 whitespace-nowrap text-sm ${statusClass}">
                    <i class="fas ${statusIcon} mr-1"></i>
                    ${esc(call.status)}
                </td>
                <td class="px-4 py-2 whitespace-nowrap text-sm">${detailsBtn}</td>
            </tr>
        `;
  });

  tableHtml += `
            </tbody>
        </table>
    `;

  container.innerHTML = summaryHtml + tableHtml; // Prepend summary
}

// --- Key usage details modal logic ---

let activeKeyUsageRerenderFn = null;

// Show the key usage details modal
window.showKeyUsageDetails = async function (key) {
  const modal = document.getElementById("keyUsageDetailsModal");
  const contentArea = document.getElementById("keyUsageDetailsContent");
  const titleElement = document.getElementById("keyUsageDetailsModalTitle");
  const keyDisplay =
    key.substring(0, 4) + "..." + key.substring(key.length - 4);

  if (!modal || !contentArea || !titleElement) {
    console.error("Key usage details modal element not found");
    showNotification("Cannot show details, page element missing", "error");
    return;
  }

  // Build the content frame (time range buttons + chart + table container)
  const controlsHtml = `
    <div class="flex items-center gap-2 mb-3 text-xs">
      <button id="keyBtn1h" class="px-2 py-1 rounded bg-gray-200 hover:bg-gray-300 text-gray-700">1 hour</button>
      <button id="keyBtn8h" class="px-2 py-1 rounded bg-gray-200 hover:bg-gray-300 text-gray-700">8 hours</button>
      <button id="keyBtn24h" class="px-2 py-1 rounded bg-gray-200 hover:bg-gray-300 text-gray-700">24 hours</button>
    </div>
    <div class="h-48 mb-4">
      <canvas id="keyUsageChart"></canvas>
    </div>
    <div id="keyUsageTable"></div>`;
  contentArea.innerHTML = controlsHtml;

  // Set the title
  titleElement.textContent = `Key ${keyDisplay} - request details`;

  // Show the modal
  modal.classList.remove("hidden");

  let keyUsageChart = null;
  let lastKeyDetailsState = { period: '1h', details: null };
  function buildKeyChartConfig(labels, successData, failureData) {
    return buildChartConfig(labels, successData, failureData);
  }
  function bucketizeKeyDetails(period, details) {
    return bucketizeDetails(period, details);
  }
  function renderKeyChartAndTable(period, details) {
    const { labels, successData, failureData } = bucketizeKeyDetails(period, details || []);
    const canvas = document.getElementById('keyUsageChart');
    if (canvas && typeof Chart !== 'undefined') {
      const cfg = buildKeyChartConfig(labels, successData, failureData);
      if (keyUsageChart) keyUsageChart.destroy();
      keyUsageChart = new Chart(canvas.getContext('2d'), cfg);
    }
    renderKeyUsageTable(details || []);
  }
  activeKeyUsageRerenderFn = () => {
    const currentModal = document.getElementById("keyUsageDetailsModal");
    if (!currentModal || currentModal.classList.contains("hidden") || !lastKeyDetailsState.details) {
      return;
    }
    renderKeyChartAndTable(lastKeyDetailsState.period, lastKeyDetailsState.details);
  };
  function renderKeyUsageTable(data) {
    const container = document.getElementById('keyUsageTable');
    if (!container) return;
    if (!data || data.length === 0) {
      container.innerHTML = `
                <div class="text-center py-10 text-gray-500">
                    <i class="fas fa-info-circle text-3xl"></i>
                    <p class="mt-2">No API calls in this period.</p>
                </div>`;
      return;
    }
    let tableHtml = `
            <table class="min-w-full divide-y divide-gray-200">
                <thead class="bg-gray-50">
                  <tr>
                    <th class="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Time</th>
                    <th class="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Model</th>
                    <th class="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Status code</th>
                    <th class="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Duration (ms)</th>
                    <th class="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Status</th>
                    <th class="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Details</th>
                  </tr>
                </thead>
                <tbody class="bg-white divide-y divide-gray-200">`;
    data.forEach((row) => {
      const timestamp = formatDateTime(row.timestamp);
      const statusClass = row.status === 'success' ? 'text-success-600' : 'text-danger-600';
      const statusIcon = row.status === 'success' ? 'fa-check-circle' : 'fa-times-circle';
      const detailsBtn = row.status === 'failure'
        ? `<button class="px-2 py-1 rounded bg-red-100 hover:bg-red-200 text-red-700 text-xs" onclick="fetchAndShowErrorDetailByInfo('${row.key}', ${row.status_code ?? 'null'}, '${row.timestamp}')">
             <i class="fas fa-info-circle mr-1"></i>Details
           </button>`
        : (row.has_detail
          ? `<button class="px-2 py-1 rounded bg-green-100 hover:bg-green-200 text-green-700 text-xs" onclick="fetchAndShowSuccessDetailByInfo('${row.key}', ${row.status_code ?? '200'}, '${row.timestamp}')">
               <i class="fas fa-info-circle mr-1"></i>Details
             </button>`
          : '-');
      tableHtml += `
        <tr>
          <td class="px-6 py-4 whitespace-nowrap text-sm text-gray-900">${timestamp}</td>
          <td class="px-6 py-4 whitespace-nowrap text-sm text-gray-500">${esc(row.model || 'N/A')}</td>
          <td class="px-6 py-4 whitespace-nowrap text-sm text-gray-500">${row.status_code ?? '-'}</td>
          <td class="px-6 py-4 whitespace-nowrap text-sm text-gray-500">${row.latency_ms ?? '-'}</td>
          <td class="px-6 py-4 whitespace-nowrap text-sm ${statusClass}"><i class="fas ${statusIcon} mr-1"></i>${esc(row.status)}</td>
          <td class="px-6 py-4 whitespace-nowrap text-sm">${detailsBtn}</td>
        </tr>`;
    });
    tableHtml += `</tbody></table>`;
    container.innerHTML = tableHtml;
  }
  async function renderForPeriod(period) {
    try {
      const details = await fetchAPI(`/api/stats/key-details?key=${encodeURIComponent(key)}&period=${period}`);
      lastKeyDetailsState = { period, details: details || [] };
      renderKeyChartAndTable(period, lastKeyDetailsState.details);
    } catch (e) {
      console.error('Failed to load key details for the period:', e);
      const tableContainer = document.getElementById('keyUsageTable');
      if (tableContainer) {
        tableContainer.innerHTML = `<div class="text-center py-10 text-danger-500">
                <i class="fas fa-exclamation-triangle text-3xl"></i>
                <p class="mt-2">Failed to load: ${esc(e.message)}</p>
            </div>`;
      }
    }
  }

  // Bind button events and load the default
  const btn1h = document.getElementById('keyBtn1h');
  const btn8h = document.getElementById('keyBtn8h');
  const btn24h = document.getElementById('keyBtn24h');
  const setActive = (activeBtn) => {
    [btn1h, btn8h, btn24h].forEach((btn) => {
      if (!btn) return;
      if (btn === activeBtn) {
        btn.classList.remove('bg-gray-200');
        btn.classList.add('bg-primary-600','text-white');
      } else {
        btn.classList.add('bg-gray-200');
        btn.classList.remove('bg-primary-600','text-white');
      }
    });
  };
  if (btn1h) btn1h.addEventListener('click', () => { setActive(btn1h); renderForPeriod('1h'); });
  if (btn8h) btn8h.addEventListener('click', () => { setActive(btn8h); renderForPeriod('8h'); });
  if (btn24h) btn24h.addEventListener('click', () => { setActive(btn24h); renderForPeriod('24h'); });
  if (btn1h) setActive(btn1h);
  renderForPeriod('1h');
};

// Close the key usage details modal
window.closeKeyUsageDetailsModal = function () {
  activeKeyUsageRerenderFn = null;
  const modal = document.getElementById("keyUsageDetailsModal");
  if (modal) {
    modal.classList.add("hidden");
  }
};

// window.renderKeyUsageDetails has moved inside showKeyUsageDetails; the leftover code here was removed.

// --- Key List Display & Pagination ---

/**
 * Displays key list items for a specific type and page.
 * @param {string} type 'valid' or 'invalid'
 * @param {number} page Page number (1-based)
 * @param {Array} keyItemsArray The array of li elements to paginate (e.g., filteredValidKeys, allInvalidKeys)
 */
function displayPage(type, page, keyItemsArray) {
  const listElement = document.getElementById(`${type}Keys`);
  const paginationControls = document.getElementById(
    `${type}PaginationControls`
  );
  if (!listElement || !paginationControls) return;

  // This function is now mostly handled by fetchAndDisplayKeys.
  // We can simplify this or remove it if all display logic is in fetchAndDisplayKeys.
  // For now, let's keep it for rendering the pagination controls as a separate step.
  setupPaginationControls(type, page, totalPages);
  updateBatchActions(type); // Update batch actions based on the currently displayed page
}

/**
 * Sets up pagination controls.
 * @param {string} type 'valid' or 'invalid'
 * @param {number} currentPage Current page number
 * @param {number} totalPages Total number of pages
 * @param {Array} keyItemsArray The array of li elements being paginated
 */
function setupPaginationControls(type, currentPage, totalPages) {
  const controlsContainer = document.getElementById(
    `${type}PaginationControls`
  );
  if (!controlsContainer) return;

  controlsContainer.innerHTML = "";

  if (totalPages <= 1) {
    return; // No controls needed for single/no page
  }

  // Base classes for all buttons (Tailwind for layout, custom for consistent styling)
  const baseButtonClasses =
    "pagination-button px-3 py-1 rounded text-sm transition-colors duration-150 ease-in-out";
  // Define hover classes that work with the custom background by adjusting opacity or a border effect.
  // Since .pagination-button defines a background, a hover effect might be a subtle border change or brightness.
  // For simplicity, we can rely on CSS for hover effects on .pagination-button:hover
  // const hoverClasses = "hover:border-purple-400"; // Example if you want JS to add specific hover behavior

  // Previous Button
  const prevButton = document.createElement("button");
  prevButton.innerHTML = '<i class="fas fa-chevron-left"></i>';
  prevButton.className = `${baseButtonClasses} disabled:opacity-50 disabled:cursor-not-allowed`;
  prevButton.disabled = currentPage === 1;
  prevButton.onclick = () => fetchAndDisplayKeys(type, currentPage - 1);
  controlsContainer.appendChild(prevButton);

  // Page Number Buttons (Logic for ellipsis)
  const maxPageButtons = 5;
  let startPage = Math.max(1, currentPage - Math.floor(maxPageButtons / 2));
  let endPage = Math.min(totalPages, startPage + maxPageButtons - 1);

  if (endPage - startPage + 1 < maxPageButtons) {
    startPage = Math.max(1, endPage - maxPageButtons + 1);
  }

  // First Page Button & Ellipsis
  if (startPage > 1) {
    const firstPageButton = document.createElement("button");
    firstPageButton.textContent = "1";
    firstPageButton.className = `${baseButtonClasses}`;
    firstPageButton.onclick = () => fetchAndDisplayKeys(type, 1);
    controlsContainer.appendChild(firstPageButton);
    if (startPage > 2) {
      const ellipsis = document.createElement("span");
      ellipsis.textContent = "...";
      ellipsis.className = "px-3 py-1 text-gray-600 text-sm"; // Adjusted color for dark theme
      controlsContainer.appendChild(ellipsis);
    }
  }

  // Middle Page Buttons
  for (let i = startPage; i <= endPage; i++) {
    const pageButton = document.createElement("button");
    pageButton.textContent = i;
    pageButton.className = `${baseButtonClasses} ${
      i === currentPage
        ? "active font-semibold" // Relies on .pagination-button.active CSS for styling
        : "" // Non-active buttons just use .pagination-button style
    }`;
    pageButton.onclick = () => fetchAndDisplayKeys(type, i);
    controlsContainer.appendChild(pageButton);
  }

  // Ellipsis & Last Page Button
  if (endPage < totalPages) {
    if (endPage < totalPages - 1) {
      const ellipsis = document.createElement("span");
      ellipsis.textContent = "...";
      ellipsis.className = "px-3 py-1 text-gray-600 text-sm"; // Adjusted color
      controlsContainer.appendChild(ellipsis);
    }
    const lastPageButton = document.createElement("button");
    lastPageButton.textContent = totalPages;
    lastPageButton.className = `${baseButtonClasses}`;
    lastPageButton.onclick = () => fetchAndDisplayKeys(type, totalPages);
    controlsContainer.appendChild(lastPageButton);
  }

  // Next Button
  const nextButton = document.createElement("button");
  nextButton.innerHTML = '<i class="fas fa-chevron-right"></i>';
  nextButton.className = `${baseButtonClasses} disabled:opacity-50 disabled:cursor-not-allowed`;
  nextButton.disabled = currentPage === totalPages;
  nextButton.onclick = () => fetchAndDisplayKeys(type, currentPage + 1);
  controlsContainer.appendChild(nextButton);
}

// --- Filtering & Searching (Valid Keys Only) ---

/**
 * Filters and searches the valid keys based on threshold and search term.
 * Updates the `filteredValidKeys` array and redisplays the first page.
 */
function filterAndSearchValidKeys() {
    fetchAndDisplayKeys('valid', 1);
}

// --- Dropdown menu features ---

// Toggle the dropdown menu
window.toggleDropdownMenu = function() {
  const dropdownMenu = document.getElementById('dropdownMenu');
  const isVisible = dropdownMenu.classList.contains('show');
  
  if (isVisible) {
    hideDropdownMenu();
  } else {
    showDropdownMenu();
  }
}

// Show the dropdown menu
function showDropdownMenu() {
  const dropdownMenu = document.getElementById('dropdownMenu');
  dropdownMenu.classList.add('show');
  
  // Hide the menu when clicking elsewhere
  document.addEventListener('click', handleOutsideClick);
}

// Hide the dropdown menu
function hideDropdownMenu() {
  const dropdownMenu = document.getElementById('dropdownMenu');
  dropdownMenu.classList.remove('show');
  
  // Remove the event listener
  document.removeEventListener('click', handleOutsideClick);
}

// Handle clicks outside the menu
function handleOutsideClick(event) {
  const dropdownToggle = document.querySelector('.dropdown-toggle');
  if (!dropdownToggle.contains(event.target)) {
    hideDropdownMenu();
  }
}

// Copy all keys
async function copyAllKeys() {
  hideDropdownMenu();
  
  try {
    // Get all keys (valid and invalid)
    const response = await fetchAPI('/api/keys/all');
    
    const allKeys = [...response.valid_keys, ...response.invalid_keys];
    
    if (allKeys.length === 0) {
      showNotification("No keys found", "warning");
      return;
    }
    
    const keysText = allKeys.join('\n');
    await copyToClipboard(keysText);
    showNotification(`Copied ${allKeys.length} keys to the clipboard`);
    
  } catch (error) {
    console.error('Failed to copy all keys:', error);
    showNotification(`Copy failed: ${error.message}`, "error");
  }
}

// Verify all keys
window.verifyAllKeys = async function() {
  hideDropdownMenu();
  
  try {
    // Get all keys (valid and invalid)
    const response = await fetchAPI('/api/keys/all');
    
    const allKeys = [...response.valid_keys, ...response.invalid_keys];
    
    if (allKeys.length === 0) {
      showNotification("No keys found to verify", "warning");
      return;
    }
    
    // Use the verify modal to show a confirmation dialog
    showVerifyModalForAllKeys(allKeys);
    
  } catch (error) {
    console.error('Failed to fetch all keys:', error);
    showNotification(`Failed to fetch keys: ${error.message}`, "error");
  }
}

// Show the modal for verifying all keys
function showVerifyModalForAllKeys(allKeys) {
  const modalElement = document.getElementById("verifyModal");
  const titleElement = document.getElementById("verifyModalTitle");
  const messageElement = document.getElementById("verifyModalMessage");
  const confirmButton = document.getElementById("confirmVerifyBtn");
  
  titleElement.textContent = "Batch verify all keys";
  messageElement.textContent = `Verify all ${allKeys.length} keys? This may take a while.`;
  confirmButton.disabled = false;
  
  // Set the confirm button handler
  confirmButton.onclick = () => executeVerifyAllKeys(allKeys);
  
  // Show the modal
  modalElement.classList.remove("hidden");
}


// Run verification of all keys
async function executeVerifyAllKeys(allKeys) {
  closeVerifyModal();
  
  // Get the batch size
  const batchSizeInput = document.getElementById("batchSize");
  const batchSize = parseInt(batchSizeInput.value, 10) || 10;
  
  // Start batch verification
  showProgressModal(`Verifying all ${allKeys.length} keys`);
  
  let allSuccessfulKeys = [];
  let allFailedKeys = {};
  let processedCount = 0;
  
  for (let i = 0; i < allKeys.length; i += batchSize) {
    const batch = allKeys.slice(i, i + batchSize);
    const progressText = `Verifying batch ${Math.floor(i / batchSize) + 1} / ${Math.ceil(allKeys.length / batchSize)} (keys ${i + 1}-${Math.min(i + batchSize, allKeys.length)})`;
    
    updateProgress(i, allKeys.length, progressText);
    addProgressLog(`Processing batch: ${batch.length} keys...`);
    
    try {
      const options = {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ keys: batch }),
      };
      const data = await fetchAPI(`/gemini/v1beta/verify-selected-keys`, options);
      
      if (data) {
        if (data.successful_keys && data.successful_keys.length > 0) {
          allSuccessfulKeys = allSuccessfulKeys.concat(data.successful_keys);
          addProgressLog(`✅ Batch succeeded: ${data.successful_keys.length}`);
        }
        if (data.failed_keys && Object.keys(data.failed_keys).length > 0) {
          Object.assign(allFailedKeys, data.failed_keys);
          addProgressLog(`❌ Batch failed: ${Object.keys(data.failed_keys).length}`, true);
        }
      } else {
        addProgressLog(`- Batch returned no data`, true);
      }
    } catch (apiError) {
      addProgressLog(`❌ Batch request failed: ${apiError.message}`, true);
      // Mark every key in this batch as failed
      batch.forEach(key => {
        allFailedKeys[key] = apiError.message;
      });
    }
    processedCount += batch.length;
    updateProgress(processedCount, allKeys.length, progressText);
  }
  
  updateProgress(
    allKeys.length,
    allKeys.length,
    `All batches verified!`
  );
  
  // Close the progress modal and show the final result
  closeProgressModal(false);
  showVerificationResultModal({
    successful_keys: allSuccessfulKeys,
    failed_keys: allFailedKeys,
    valid_count: allSuccessfulKeys.length,
    invalid_count: Object.keys(allFailedKeys).length
  });
}