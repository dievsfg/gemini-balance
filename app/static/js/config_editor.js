// Constants
const SENSITIVE_INPUT_CLASS = "sensitive-input";
const ARRAY_ITEM_CLASS = "array-item";
const ARRAY_INPUT_CLASS = "array-input";
const MAP_ITEM_CLASS = "map-item";
const MAP_KEY_INPUT_CLASS = "map-key-input";
const MAP_VALUE_INPUT_CLASS = "map-value-input";
const CUSTOM_HEADER_ITEM_CLASS = "custom-header-item";
const CUSTOM_HEADER_KEY_INPUT_CLASS = "custom-header-key-input";
const CUSTOM_HEADER_VALUE_INPUT_CLASS = "custom-header-value-input";
const SAFETY_SETTING_ITEM_CLASS = "safety-setting-item";
const SHOW_CLASS = "show"; // For modals
const API_KEY_REGEX = /((AIzaSy\S{33})|(AQ\.[a-zA-Z0-9_\-]{30,80}))/g;
const PROXY_REGEX =
  /(?:https?|socks5):\/\/(?:[^:@\/]+(?::[^@\/]+)?@)?(?:[^:\/\s]+)(?::\d+)?/g;
const VERTEX_API_KEY_REGEX = /AQ\.[a-zA-Z0-9_\-]{50}/g; // Vertex Express API key regex
const MASKED_VALUE = "••••••••";

// API Keys Pagination Constants
const API_KEYS_PER_PAGE = 20; // Number of API keys per page
let currentApiKeyPage = 1;
let totalApiKeyPages = 1;
let allApiKeys = []; // All API keys
let filteredApiKeys = []; // Filtered API keys

// DOM Elements - Global Scope for frequently accessed elements
const safetySettingsContainer = document.getElementById(
  "SAFETY_SETTINGS_container"
);
const thinkingModelsContainer = document.getElementById(
  "THINKING_MODELS_container"
);
const apiKeyModal = document.getElementById("apiKeyModal");
const apiKeyBulkInput = document.getElementById("apiKeyBulkInput");
const apiKeySearchInput = document.getElementById("apiKeySearchInput");
const bulkDeleteApiKeyModal = document.getElementById("bulkDeleteApiKeyModal");
const bulkDeleteApiKeyInput = document.getElementById("bulkDeleteApiKeyInput");
const proxyModal = document.getElementById("proxyModal");
const proxyBulkInput = document.getElementById("proxyBulkInput");
const bulkDeleteProxyModal = document.getElementById("bulkDeleteProxyModal");
const bulkDeleteProxyInput = document.getElementById("bulkDeleteProxyInput");
const resetConfirmModal = document.getElementById("resetConfirmModal");
const configForm = document.getElementById("configForm"); // Added for frequent use

// Vertex Express API Key Modal Elements
const vertexApiKeyModal = document.getElementById("vertexApiKeyModal");
const vertexApiKeyBulkInput = document.getElementById("vertexApiKeyBulkInput");
const bulkDeleteVertexApiKeyModal = document.getElementById(
  "bulkDeleteVertexApiKeyModal"
);
const bulkDeleteVertexApiKeyInput = document.getElementById(
  "bulkDeleteVertexApiKeyInput"
);

// Model Helper Modal Elements
const modelHelperModal = document.getElementById("modelHelperModal");
const modelHelperTitleElement = document.getElementById("modelHelperTitle");
const modelHelperSearchInput = document.getElementById(
  "modelHelperSearchInput"
);
const modelHelperListContainer = document.getElementById(
  "modelHelperListContainer"
);
const closeModelHelperModalBtn = document.getElementById(
  "closeModelHelperModalBtn"
);
const cancelModelHelperBtn = document.getElementById("cancelModelHelperBtn");

let cachedModelsList = null;
let currentModelHelperTarget = null; // { type: 'input'/'array', target: elementOrIdOrKey }
let isConfigLoaded = false;
let isConfigSaving = false;

/**
 * Update the state and text of the save and reset buttons, so settings are not overwritten before loading finishes or after an error
 * @param {'loading'|'ready'|'saving'|'resetting'|'error'} state
 */
function updateConfigActionButtonsState(state) {
  const saveBtn = document.getElementById("saveBtn");
  const resetBtn = document.getElementById("resetBtn");

  const setBtnDisabled = (btn, disabled) => {
    if (!btn) return;
    btn.disabled = disabled;
    if (disabled) {
      btn.classList.add("opacity-50", "cursor-not-allowed");
    } else {
      btn.classList.remove("opacity-50", "cursor-not-allowed");
    }
  };

  if (state === "loading") {
    setBtnDisabled(saveBtn, true);
    setBtnDisabled(resetBtn, true);
    if (saveBtn) saveBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Loading settings...';
    if (resetBtn) resetBtn.innerHTML = '<i class="fas fa-undo"></i> Reset settings';
  } else if (state === "ready") {
    setBtnDisabled(saveBtn, false);
    setBtnDisabled(resetBtn, false);
    if (saveBtn) saveBtn.innerHTML = '<i class="fas fa-save"></i> Save settings';
    if (resetBtn) resetBtn.innerHTML = '<i class="fas fa-undo"></i> Reset settings';
  } else if (state === "saving") {
    setBtnDisabled(saveBtn, true);
    setBtnDisabled(resetBtn, true);
    if (saveBtn) saveBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Saving...';
  } else if (state === "resetting") {
    setBtnDisabled(saveBtn, true);
    setBtnDisabled(resetBtn, true);
    if (resetBtn) resetBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Resetting...';
  } else if (state === "error") {
    setBtnDisabled(saveBtn, true);
    setBtnDisabled(resetBtn, true);
    if (saveBtn) saveBtn.innerHTML = '<i class="fas fa-exclamation-triangle"></i> Load failed (saving disabled)';
    if (resetBtn) resetBtn.innerHTML = '<i class="fas fa-undo"></i> Reset settings';
  }
}

// Modal Control Functions
function openModal(modalElement) {
  if (modalElement) {
    modalElement.classList.add(SHOW_CLASS);
  }
}

function closeModal(modalElement) {
  if (modalElement) {
    modalElement.classList.remove(SHOW_CLASS);
  }
}

document.addEventListener("DOMContentLoaded", function () {
  // Initialize configuration
  initConfig();

  // Tab switching
  const tabButtons = document.querySelectorAll(".tab-btn");
  tabButtons.forEach((button) => {
    button.addEventListener("click", function (e) {
      e.stopPropagation();
      const tabId = this.getAttribute("data-tab");
      switchTab(tabId);
    });
  });

  // Upload provider switching
  const uploadProviderSelect = document.getElementById("UPLOAD_PROVIDER");
  if (uploadProviderSelect) {
    uploadProviderSelect.addEventListener("change", function () {
      toggleProviderConfig(this.value);
    });
  }

  // Input control for the check interval in hours
  const checkIntervalInput = document.getElementById("CHECK_INTERVAL_HOURS");
  if (checkIntervalInput) {
    checkIntervalInput.addEventListener("input", function () {
      let value = parseFloat(this.value);
      if (isNaN(value) || value < 0) {
        this.value = 0;
      }
    });
    
    checkIntervalInput.addEventListener("change", function () {
      let value = parseFloat(this.value);
      if (isNaN(value) || value < 0) {
        this.value = 0;
      }
    });
  }

  // Input control and unit conversion hint for admin session expiry
  const sessionExpireInput = document.getElementById("ADMIN_SESSION_EXPIRE");
  const sessionExpireHint = document.getElementById("ADMIN_SESSION_EXPIRE_hint");
  if (sessionExpireInput && sessionExpireHint) {
    const updateSessionHint = function () {
      let seconds = parseFloat(sessionExpireInput.value);
      if (isNaN(seconds) || seconds < 300) {
        sessionExpireHint.textContent = "Note: the minimum valid value is 300 seconds (5 minutes).";
        return;
      }
      const minutes = Math.round(Math.min(seconds, 3600) / 60);
      sessionExpireHint.textContent = `Signed out after ${minutes} minutes idle. Sessions always end after 24 hours.`;
    };
    sessionExpireInput.addEventListener("input", updateSessionHint);
    sessionExpireInput.addEventListener("change", updateSessionHint);
  }

  // Toggle switch events
  const toggleSwitches = document.querySelectorAll(".toggle-switch");
  toggleSwitches.forEach((toggleSwitch) => {
    toggleSwitch.addEventListener("click", function (e) {
      e.stopPropagation();
      const checkbox = this.querySelector('input[type="checkbox"]');
      if (checkbox) {
        checkbox.checked = !checkbox.checked;
      }
    });
  });

  // Save button
  const saveBtn = document.getElementById("saveBtn");
  if (saveBtn) {
    saveBtn.addEventListener("click", saveConfig);
  }

  // Reset button
  const resetBtn = document.getElementById("resetBtn");
  if (resetBtn) {
    resetBtn.addEventListener("click", resetConfig); // resetConfig will open the modal
  }

  // Scroll buttons
  window.addEventListener("scroll", toggleScrollButtons);

  // API Key Modal Elements and Events
  const addApiKeyBtn = document.getElementById("addApiKeyBtn");
  const closeApiKeyModalBtn = document.getElementById("closeApiKeyModalBtn");
  const cancelAddApiKeyBtn = document.getElementById("cancelAddApiKeyBtn");
  const confirmAddApiKeyBtn = document.getElementById("confirmAddApiKeyBtn");

  if (addApiKeyBtn) {
    addApiKeyBtn.addEventListener("click", () => {
      openModal(apiKeyModal);
      if (apiKeyBulkInput) apiKeyBulkInput.value = "";
    });
  }
  if (closeApiKeyModalBtn)
    closeApiKeyModalBtn.addEventListener("click", () =>
      closeModal(apiKeyModal)
    );
  if (cancelAddApiKeyBtn)
    cancelAddApiKeyBtn.addEventListener("click", () => closeModal(apiKeyModal));
  if (confirmAddApiKeyBtn)
    confirmAddApiKeyBtn.addEventListener("click", handleBulkAddApiKeys);
  if (apiKeySearchInput)
    apiKeySearchInput.addEventListener("input", handleApiKeySearch);

  // API Key Pagination Event Listeners
  const apiKeyPrevBtn = document.getElementById("apiKeyPrevBtn");
  const apiKeyNextBtn = document.getElementById("apiKeyNextBtn");
  
  if (apiKeyPrevBtn) {
    apiKeyPrevBtn.addEventListener("click", prevApiKeyPage);
  }
  if (apiKeyNextBtn) {
    apiKeyNextBtn.addEventListener("click", nextApiKeyPage);
  }

  // Bulk Delete API Key Modal Elements and Events
  const bulkDeleteApiKeyBtn = document.getElementById("bulkDeleteApiKeyBtn");
  const closeBulkDeleteModalBtn = document.getElementById(
    "closeBulkDeleteModalBtn"
  );
  const cancelBulkDeleteApiKeyBtn = document.getElementById(
    "cancelBulkDeleteApiKeyBtn"
  );
  const confirmBulkDeleteApiKeyBtn = document.getElementById(
    "confirmBulkDeleteApiKeyBtn"
  );

  if (bulkDeleteApiKeyBtn) {
    bulkDeleteApiKeyBtn.addEventListener("click", () => {
      openModal(bulkDeleteApiKeyModal);
      if (bulkDeleteApiKeyInput) bulkDeleteApiKeyInput.value = "";
    });
  }
  if (closeBulkDeleteModalBtn)
    closeBulkDeleteModalBtn.addEventListener("click", () =>
      closeModal(bulkDeleteApiKeyModal)
    );
  if (cancelBulkDeleteApiKeyBtn)
    cancelBulkDeleteApiKeyBtn.addEventListener("click", () =>
      closeModal(bulkDeleteApiKeyModal)
    );
  if (confirmBulkDeleteApiKeyBtn)
    confirmBulkDeleteApiKeyBtn.addEventListener(
      "click",
      handleBulkDeleteApiKeys
    );

  // Proxy Modal Elements and Events
  const addProxyBtn = document.getElementById("addProxyBtn");
  const closeProxyModalBtn = document.getElementById("closeProxyModalBtn");
  const cancelAddProxyBtn = document.getElementById("cancelAddProxyBtn");
  const confirmAddProxyBtn = document.getElementById("confirmAddProxyBtn");
  
  // Proxy Check Elements and Events
  const checkAllProxiesBtn = document.getElementById("checkAllProxiesBtn");
  const proxyCheckModal = document.getElementById("proxyCheckModal");
  const closeProxyCheckModalBtn = document.getElementById("closeProxyCheckModalBtn");
  const closeProxyCheckBtn = document.getElementById("closeProxyCheckBtn");
  const retryFailedProxiesBtn = document.getElementById("retryFailedProxiesBtn");

  if (addProxyBtn) {
    addProxyBtn.addEventListener("click", () => {
      openModal(proxyModal);
      if (proxyBulkInput) proxyBulkInput.value = "";
    });
  }
  
  if (checkAllProxiesBtn) {
    checkAllProxiesBtn.addEventListener("click", checkAllProxies);
  }
  
  if (closeProxyCheckModalBtn) {
    closeProxyCheckModalBtn.addEventListener("click", () => closeModal(proxyCheckModal));
  }
  
  if (closeProxyCheckBtn) {
    closeProxyCheckBtn.addEventListener("click", () => closeModal(proxyCheckModal));
  }
  
  if (retryFailedProxiesBtn) {
    retryFailedProxiesBtn.addEventListener("click", () => {
      // Retry failed proxy checks
      checkAllProxies();
    });
  }
  if (closeProxyModalBtn)
    closeProxyModalBtn.addEventListener("click", () => closeModal(proxyModal));
  if (cancelAddProxyBtn)
    cancelAddProxyBtn.addEventListener("click", () => closeModal(proxyModal));
  if (confirmAddProxyBtn)
    confirmAddProxyBtn.addEventListener("click", handleBulkAddProxies);

  // Bulk Delete Proxy Modal Elements and Events
  const bulkDeleteProxyBtn = document.getElementById("bulkDeleteProxyBtn");
  const closeBulkDeleteProxyModalBtn = document.getElementById(
    "closeBulkDeleteProxyModalBtn"
  );
  const cancelBulkDeleteProxyBtn = document.getElementById(
    "cancelBulkDeleteProxyBtn"
  );
  const confirmBulkDeleteProxyBtn = document.getElementById(
    "confirmBulkDeleteProxyBtn"
  );

  if (bulkDeleteProxyBtn) {
    bulkDeleteProxyBtn.addEventListener("click", () => {
      openModal(bulkDeleteProxyModal);
      if (bulkDeleteProxyInput) bulkDeleteProxyInput.value = "";
    });
  }
  if (closeBulkDeleteProxyModalBtn)
    closeBulkDeleteProxyModalBtn.addEventListener("click", () =>
      closeModal(bulkDeleteProxyModal)
    );
  if (cancelBulkDeleteProxyBtn)
    cancelBulkDeleteProxyBtn.addEventListener("click", () =>
      closeModal(bulkDeleteProxyModal)
    );
  if (confirmBulkDeleteProxyBtn)
    confirmBulkDeleteProxyBtn.addEventListener(
      "click",
      handleBulkDeleteProxies
    );

  // Proxy master toggle event listener
  const proxiesEnabledCheckbox = document.getElementById("PROXIES_ENABLED");
  if (proxiesEnabledCheckbox) {
    proxiesEnabledCheckbox.addEventListener(
      "change",
      updateProxiesEnabledUIState
    );
  }

  // Reset Confirmation Modal Elements and Events
  const closeResetModalBtn = document.getElementById("closeResetModalBtn");
  const cancelResetBtn = document.getElementById("cancelResetBtn");
  const confirmResetBtn = document.getElementById("confirmResetBtn");

  if (closeResetModalBtn)
    closeResetModalBtn.addEventListener("click", () =>
      closeModal(resetConfirmModal)
    );
  if (cancelResetBtn)
    cancelResetBtn.addEventListener("click", () =>
      closeModal(resetConfirmModal)
    );
  if (confirmResetBtn) {
    confirmResetBtn.addEventListener("click", () => {
      closeModal(resetConfirmModal);
      executeReset();
    });
  }

  // Click outside modal to close
  window.addEventListener("click", (event) => {
    const modals = [
      apiKeyModal,
      resetConfirmModal,
      bulkDeleteApiKeyModal,
      proxyModal,
      bulkDeleteProxyModal,
      vertexApiKeyModal, // Added
      bulkDeleteVertexApiKeyModal, // Added
      modelHelperModal,
    ];
    modals.forEach((modal) => {
      if (event.target === modal) {
        closeModal(modal);
      }
    });
  });

  // Removed static token generation button event listener, now handled dynamically if needed or by specific buttons.

  // Authentication token generation button
  const generateAuthTokenBtn = document.getElementById("generateAuthTokenBtn");
  const authTokenInput = document.getElementById("AUTH_TOKEN");
  if (generateAuthTokenBtn && authTokenInput) {
    generateAuthTokenBtn.addEventListener("click", function () {
      const newToken = generateRandomToken(); // Assuming generateRandomToken is defined elsewhere
      authTokenInput.value = newToken;
      if (authTokenInput.classList.contains(SENSITIVE_INPUT_CLASS)) {
        const event = new Event("focusout", {
          bubbles: true,
          cancelable: true,
        });
        authTokenInput.dispatchEvent(event);
      }
      showNotification("New auth token generated", "success");
    });
  }

  // Event delegation for THINKING_MODELS input changes to update budget map keys
  if (thinkingModelsContainer) {
    thinkingModelsContainer.addEventListener("input", function (event) {
      const target = event.target;
      if (
        target &&
        target.classList.contains(ARRAY_INPUT_CLASS) &&
        target.closest(`.${ARRAY_ITEM_CLASS}[data-model-id]`)
      ) {
        const modelInput = target;
        const modelItem = modelInput.closest(`.${ARRAY_ITEM_CLASS}`);
        const modelId = modelItem.getAttribute("data-model-id");
        const budgetKeyInput = document.querySelector(
          `.${MAP_KEY_INPUT_CLASS}[data-model-id="${modelId}"]`
        );
        if (budgetKeyInput) {
          budgetKeyInput.value = modelInput.value;
        }
      }
    });
  }

  // Event delegation for dynamically added remove buttons and generate token buttons within array items
  if (configForm) {
    // Ensure configForm exists before adding event listener
    configForm.addEventListener("click", function (event) {
      const target = event.target;
      const removeButton = target.closest(".remove-btn");
      const generateButton = target.closest(".generate-btn");

      if (removeButton && removeButton.closest(`.${ARRAY_ITEM_CLASS}`)) {
        const arrayItem = removeButton.closest(`.${ARRAY_ITEM_CLASS}`);
        const parentContainer = arrayItem.parentElement;
        const isThinkingModelItem =
          arrayItem.hasAttribute("data-model-id") &&
          parentContainer &&
          parentContainer.id === "THINKING_MODELS_container";
        const isSafetySettingItem = arrayItem.classList.contains(
          SAFETY_SETTING_ITEM_CLASS
        );

        if (isThinkingModelItem) {
          const modelId = arrayItem.getAttribute("data-model-id");
          const budgetMapItem = document.querySelector(
            `.${MAP_ITEM_CLASS}[data-model-id="${modelId}"]`
          );
          if (budgetMapItem) {
            budgetMapItem.remove();
          }
          // Check and add placeholder for budget map if empty
          const budgetContainer = document.getElementById(
            "THINKING_BUDGET_MAP_container"
          );
          if (budgetContainer && budgetContainer.children.length === 0) {
            budgetContainer.innerHTML =
              '<div class="text-gray-500 text-sm italic">Add a thinking model above and its budget will be linked automatically.</div>';
          }
        }
        arrayItem.remove();
        // Check and add placeholder for safety settings if empty
        if (
          isSafetySettingItem &&
          parentContainer &&
          parentContainer.children.length === 0
        ) {
          parentContainer.innerHTML =
            '<div class="text-gray-500 text-sm italic">Define safety filter thresholds for models.</div>';
        }
      } else if (
        generateButton &&
        generateButton.closest(`.${ARRAY_ITEM_CLASS}`)
      ) {
        const inputField = generateButton
          .closest(`.${ARRAY_ITEM_CLASS}`)
          .querySelector(`.${ARRAY_INPUT_CLASS}`);
        if (inputField) {
          const newToken = generateRandomToken();
          inputField.value = newToken;
          if (inputField.classList.contains(SENSITIVE_INPUT_CLASS)) {
            const event = new Event("focusout", {
              bubbles: true,
              cancelable: true,
            });
            inputField.dispatchEvent(event);
          }
          showNotification("New token generated", "success");
        }
      }
    });
  }

  // Add Safety Setting button
  const addSafetySettingBtn = document.getElementById("addSafetySettingBtn");
  if (addSafetySettingBtn) {
    addSafetySettingBtn.addEventListener("click", () => addSafetySettingItem());
  }

  // Add Custom Header button
  const addCustomHeaderBtn = document.getElementById("addCustomHeaderBtn");
  if (addCustomHeaderBtn) {
    addCustomHeaderBtn.addEventListener("click", () => addCustomHeaderItem());
  }

  initializeSensitiveFields(); // Initialize sensitive field handling

  // Vertex Express API Key Modal Elements and Events
  const addVertexApiKeyBtn = document.getElementById("addVertexApiKeyBtn");
  const closeVertexApiKeyModalBtn = document.getElementById(
    "closeVertexApiKeyModalBtn"
  );
  const cancelAddVertexApiKeyBtn = document.getElementById(
    "cancelAddVertexApiKeyBtn"
  );
  const confirmAddVertexApiKeyBtn = document.getElementById(
    "confirmAddVertexApiKeyBtn"
  );
  const bulkDeleteVertexApiKeyBtn = document.getElementById(
    "bulkDeleteVertexApiKeyBtn"
  );
  const closeBulkDeleteVertexModalBtn = document.getElementById(
    "closeBulkDeleteVertexModalBtn"
  );
  const cancelBulkDeleteVertexApiKeyBtn = document.getElementById(
    "cancelBulkDeleteVertexApiKeyBtn"
  );
  const confirmBulkDeleteVertexApiKeyBtn = document.getElementById(
    "confirmBulkDeleteVertexApiKeyBtn"
  );

  if (addVertexApiKeyBtn) {
    addVertexApiKeyBtn.addEventListener("click", () => {
      openModal(vertexApiKeyModal);
      if (vertexApiKeyBulkInput) vertexApiKeyBulkInput.value = "";
    });
  }
  if (closeVertexApiKeyModalBtn)
    closeVertexApiKeyModalBtn.addEventListener("click", () =>
      closeModal(vertexApiKeyModal)
    );
  if (cancelAddVertexApiKeyBtn)
    cancelAddVertexApiKeyBtn.addEventListener("click", () =>
      closeModal(vertexApiKeyModal)
    );
  if (confirmAddVertexApiKeyBtn)
    confirmAddVertexApiKeyBtn.addEventListener(
      "click",
      handleBulkAddVertexApiKeys
    );

  if (bulkDeleteVertexApiKeyBtn) {
    bulkDeleteVertexApiKeyBtn.addEventListener("click", () => {
      openModal(bulkDeleteVertexApiKeyModal);
      if (bulkDeleteVertexApiKeyInput) bulkDeleteVertexApiKeyInput.value = "";
    });
  }
  if (closeBulkDeleteVertexModalBtn)
    closeBulkDeleteVertexModalBtn.addEventListener("click", () =>
      closeModal(bulkDeleteVertexApiKeyModal)
    );
  if (cancelBulkDeleteVertexApiKeyBtn)
    cancelBulkDeleteVertexApiKeyBtn.addEventListener("click", () =>
      closeModal(bulkDeleteVertexApiKeyModal)
    );
  if (confirmBulkDeleteVertexApiKeyBtn)
    confirmBulkDeleteVertexApiKeyBtn.addEventListener(
      "click",
      handleBulkDeleteVertexApiKeys
    );

  // Model Helper Modal Event Listeners
  if (closeModelHelperModalBtn) {
    closeModelHelperModalBtn.addEventListener("click", () =>
      closeModal(modelHelperModal)
    );
  }
  if (cancelModelHelperBtn) {
    cancelModelHelperBtn.addEventListener("click", () =>
      closeModal(modelHelperModal)
    );
  }
  if (modelHelperSearchInput) {
    modelHelperSearchInput.addEventListener("input", () =>
      renderModelsInModal()
    );
  }

  // Add event listeners to all model helper trigger buttons
  const modelHelperTriggerBtns = document.querySelectorAll(
    ".model-helper-trigger-btn"
  );
  modelHelperTriggerBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetInputId = btn.dataset.targetInputId;
      const targetArrayKey = btn.dataset.targetArrayKey;

      if (targetInputId) {
        currentModelHelperTarget = {
          type: "input",
          target: document.getElementById(targetInputId),
        };
      } else if (targetArrayKey) {
        currentModelHelperTarget = { type: "array", targetKey: targetArrayKey };
      }
      openModelHelperModal();
    });
  });
}); // <-- DOMContentLoaded end

/**
 * Initializes sensitive input field behavior (masking/unmasking).
 */
function initializeSensitiveFields() {
  if (!configForm) return;

  // Helper function: Mask field
  function maskField(field) {
    if (field.value && field.value !== MASKED_VALUE) {
      field.setAttribute("data-real-value", field.value);
      field.value = MASKED_VALUE;
    } else if (!field.value) {
      // If field value is empty string
      field.removeAttribute("data-real-value");
      // Ensure empty value doesn't show as asterisks
      if (field.value === MASKED_VALUE) field.value = "";
    }
  }

  // Helper function: Unmask field
  function unmaskField(field) {
    if (field.hasAttribute("data-real-value")) {
      field.value = field.getAttribute("data-real-value");
    }
    // If no data-real-value and value is MASKED_VALUE, it might be an initial empty sensitive field, clear it
    else if (
      field.value === MASKED_VALUE &&
      !field.hasAttribute("data-real-value")
    ) {
      field.value = "";
    }
  }

  // Initial masking for existing sensitive fields on page load
  // This function is called after populateForm and after dynamic element additions (via event delegation)
  function initialMaskAllExisting() {
    const sensitiveFields = configForm.querySelectorAll(
      `.${SENSITIVE_INPUT_CLASS}`
    );
    sensitiveFields.forEach((field) => {
      if (field.type === "password") {
        // For password fields, browser handles it. We just ensure data-original-type is set
        // and if it has a value, we also store data-real-value so it can be shown when switched to text
        if (field.value) {
          field.setAttribute("data-real-value", field.value);
        }
        // No need to set to MASKED_VALUE as browser handles it.
      } else if (
        field.type === "text" ||
        field.tagName.toLowerCase() === "textarea"
      ) {
        maskField(field);
      }
    });
  }
  initialMaskAllExisting();

  // Event delegation for dynamic and static fields
  configForm.addEventListener("focusin", function (event) {
    const target = event.target;
    if (target.classList.contains(SENSITIVE_INPUT_CLASS)) {
      if (target.type === "password") {
        // Record original type to switch back on blur
        if (!target.hasAttribute("data-original-type")) {
          target.setAttribute("data-original-type", "password");
        }
        target.type = "text"; // Switch to text type to show content
        // If data-real-value exists (e.g., set during populateForm), use it
        if (target.hasAttribute("data-real-value")) {
          target.value = target.getAttribute("data-real-value");
        }
        // Otherwise, the browser's existing password value will be shown directly
      } else {
        // For type="text" or textarea
        unmaskField(target);
      }
    }
  });

  configForm.addEventListener("focusout", function (event) {
    const target = event.target;
    if (target.classList.contains(SENSITIVE_INPUT_CLASS)) {
      // First, if the field is currently text and has a value, update data-real-value
      if (
        target.type === "text" ||
        target.tagName.toLowerCase() === "textarea"
      ) {
        if (target.value && target.value !== MASKED_VALUE) {
          target.setAttribute("data-real-value", target.value);
        } else if (!target.value) {
          // If value is empty, remove data-real-value
          target.removeAttribute("data-real-value");
        }
      }

      // Then handle type switching and masking
      if (
        target.getAttribute("data-original-type") === "password" &&
        target.type === "text"
      ) {
        target.type = "password"; // Switch back to password type
        // For password type, browser handles masking automatically, no need to set MASKED_VALUE manually
        // data-real-value has already been updated by the logic above
      } else if (
        target.type === "text" ||
        target.tagName.toLowerCase() === "textarea"
      ) {
        // For text or textarea sensitive fields, perform masking
        maskField(target);
      }
    }
  });
}

/**
 * Generates a UUID.
 * @returns {string} A new UUID.
 */
function generateUUID() {
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, function (c) {
    var r = (Math.random() * 16) | 0,
      v = c == "x" ? r : (r & 0x3) | 0x8;
    return v.toString(16);
  });
}

/**
 * Initializes the configuration by fetching it from the server and populating the form.
 */
async function initConfig() {
  isConfigLoaded = false;
  updateConfigActionButtonsState("loading");
  try {
    showNotification("Loading settings...", "info");
    const response = await fetch("/api/config", { cache: "no-store" });

    if (!response.ok) {
      throw new Error(`HTTP error! status: ${response.status}`);
    }

    const config = await response.json();

    // Make sure array fields have defaults
    if (
      !config.API_KEYS ||
      !Array.isArray(config.API_KEYS) ||
      config.API_KEYS.length === 0
    ) {
      config.API_KEYS = ["Enter an API key here"];
    }

    if (
      !config.ALLOWED_TOKENS ||
      !Array.isArray(config.ALLOWED_TOKENS) ||
      config.ALLOWED_TOKENS.length === 0
    ) {
      config.ALLOWED_TOKENS = [""];
    }

    if (
      !config.IMAGE_MODELS ||
      !Array.isArray(config.IMAGE_MODELS) ||
      config.IMAGE_MODELS.length === 0
    ) {
      config.IMAGE_MODELS = ["gemini-1.5-pro-latest"];
    }

    if (
      !config.SEARCH_MODELS ||
      !Array.isArray(config.SEARCH_MODELS) ||
      config.SEARCH_MODELS.length === 0
    ) {
      config.SEARCH_MODELS = ["gemini-1.5-flash-latest"];
    }

    if (
      !config.FILTERED_MODELS ||
      !Array.isArray(config.FILTERED_MODELS) ||
      config.FILTERED_MODELS.length === 0
    ) {
      config.FILTERED_MODELS = ["gemini-1.0-pro-latest"];
    }
    // --- Default for VERTEX_API_KEYS ---
    if (!config.VERTEX_API_KEYS || !Array.isArray(config.VERTEX_API_KEYS)) {
      config.VERTEX_API_KEYS = [];
    }
    // --- Default for VERTEX_EXPRESS_BASE_URL ---
    if (typeof config.VERTEX_EXPRESS_BASE_URL === "undefined") {
      config.VERTEX_EXPRESS_BASE_URL = "";
    }
    // --- Defaults for PROXIES and the proxy switch ---
    if (typeof config.PROXIES_ENABLED === "undefined") {
      config.PROXIES_ENABLED = true; // Master switch on by default
    }
    if (!config.PROXIES || !Array.isArray(config.PROXIES)) {
      config.PROXIES = []; // Empty array by default
    }
    if (!config.DISABLED_PROXIES || !Array.isArray(config.DISABLED_PROXIES)) {
      config.DISABLED_PROXIES = []; // Empty array by default
    }
    // --- Defaults for new fields ---
    if (!config.THINKING_MODELS || !Array.isArray(config.THINKING_MODELS)) {
      config.THINKING_MODELS = []; // Empty array by default
    }
    if (
      !config.THINKING_BUDGET_MAP ||
      typeof config.THINKING_BUDGET_MAP !== "object" ||
      config.THINKING_BUDGET_MAP === null
    ) {
      config.THINKING_BUDGET_MAP = {}; // Empty object by default
    }
    // --- Default for CUSTOM_HEADERS ---
    if (
      !config.CUSTOM_HEADERS ||
      typeof config.CUSTOM_HEADERS !== "object" ||
      config.CUSTOM_HEADERS === null
    ) {
      config.CUSTOM_HEADERS = {}; // Empty object by default
    }
    // --- Default for SAFETY_SETTINGS ---
    if (!config.SAFETY_SETTINGS || !Array.isArray(config.SAFETY_SETTINGS)) {
      config.SAFETY_SETTINGS = []; // Empty array by default
    }
    // --- End: default for SAFETY_SETTINGS ---
    if (typeof config.URL_CONTEXT_ENABLED === "undefined") {
      config.URL_CONTEXT_ENABLED = true;
    }
    if (!config.URL_CONTEXT_MODELS || !Array.isArray(config.URL_CONTEXT_MODELS)) {
      config.URL_CONTEXT_MODELS = [];
    }
 
    // --- Defaults for error log auto-delete settings ---
    if (typeof config.AUTO_DELETE_ERROR_LOGS_ENABLED === "undefined") {
      config.AUTO_DELETE_ERROR_LOGS_ENABLED = false;
    }
    if (typeof config.AUTO_DELETE_ERROR_LOGS_DAYS === "undefined") {
      config.AUTO_DELETE_ERROR_LOGS_DAYS = 7;
    }
    // Whether error logs record the request body (off by default)
    if (typeof config.ERROR_LOG_RECORD_REQUEST_BODY === "undefined") {
      config.ERROR_LOG_RECORD_REQUEST_BODY = false;
    }
    // --- End: defaults for error log auto-delete settings ---

    // --- Defaults for request log auto-delete settings ---
    if (typeof config.AUTO_DELETE_REQUEST_LOGS_ENABLED === "undefined") {
      config.AUTO_DELETE_REQUEST_LOGS_ENABLED = false;
    }
    if (typeof config.AUTO_DELETE_REQUEST_LOGS_DAYS === "undefined") {
      config.AUTO_DELETE_REQUEST_LOGS_DAYS = 30;
    }
    // --- End: defaults for request log auto-delete settings ---

    if (typeof config.RECORD_SUCCESS_LOG_DETAIL_ENABLED === "undefined") {
      config.RECORD_SUCCESS_LOG_DETAIL_ENABLED = true;
    }
    if (typeof config.SUCCESS_LOG_MAX_RECORDS === "undefined") {
      config.SUCCESS_LOG_MAX_RECORDS = 300;
    }

    // --- Defaults for retry interval settings ---
    if (typeof config.RETRY_INTERVALS === "undefined") {
      config.RETRY_INTERVALS = "";
    }
    // --- End: defaults for retry interval settings ---

    // --- Defaults for fake streaming settings ---
    if (typeof config.FAKE_STREAM_ENABLED === "undefined") {
      config.FAKE_STREAM_ENABLED = false;
    }
    if (typeof config.GEMINI_FAKE_STREAM_ENABLED === "undefined") {
      config.GEMINI_FAKE_STREAM_ENABLED = false;
    }
    if (typeof config.FAKE_STREAM_CHECK_FINISH_REASON === "undefined") {
      config.FAKE_STREAM_CHECK_FINISH_REASON = false;
    }
    if (typeof config.FAKE_STREAM_WAIT_UPSTREAM_ENABLED === "undefined") {
      config.FAKE_STREAM_WAIT_UPSTREAM_ENABLED = false;
    }
    if (typeof config.FAKE_STREAM_MAX_WAIT_SECONDS === "undefined") {
      config.FAKE_STREAM_MAX_WAIT_SECONDS = 5;
    }
    if (typeof config.FAKE_STREAM_EMPTY_DATA_INTERVAL_SECONDS === "undefined") {
      config.FAKE_STREAM_EMPTY_DATA_INTERVAL_SECONDS = 5;
    }
    if (typeof config.FAKE_STREAM_UPSTREAM_STREAMING === "undefined") {
      config.FAKE_STREAM_UPSTREAM_STREAMING = false;
    }
    if (typeof config.FAKE_STREAM_STREAMING_TIMEOUT_SECONDS === "undefined") {
      config.FAKE_STREAM_STREAMING_TIMEOUT_SECONDS = 120;
    }
    // --- End: defaults for fake streaming settings ---

    populateForm(config);
    const expireInput = document.getElementById("ADMIN_SESSION_EXPIRE");
    if (expireInput && expireInput.value) {
      expireInput.dispatchEvent(new Event("input"));
    }
    // After populateForm, initialize masking for all populated sensitive fields
    if (configForm) {
      // Ensure form exists
      initializeSensitiveFields(); // Call initializeSensitiveFields to handle initial masking
    }

    // Ensure upload provider has a default value
    const uploadProvider = document.getElementById("UPLOAD_PROVIDER");
    if (uploadProvider && !uploadProvider.value) {
      uploadProvider.value = "smms"; // Default to smms
      toggleProviderConfig("smms");
    }

    isConfigLoaded = true;
    updateConfigActionButtonsState("ready");
    showNotification("Settings loaded", "success");
  } catch (error) {
    isConfigLoaded = false;
    updateConfigActionButtonsState("error");
    console.error("Failed to load settings:", error);
    showNotification(
      "Failed to load settings. Saving is locked to prevent data loss; refresh and try again: " + error.message,
      "error"
    );
  }
}

/**
 * Populates the configuration form with data.
 * @param {object} config - The configuration object.
 */
function populateForm(config) {
  const modelIdMap = {}; // modelName -> modelId

  // 1. Clear existing dynamic content first
  const arrayContainers = document.querySelectorAll(".array-container");
  arrayContainers.forEach((container) => {
    container.innerHTML = ""; // Clear all array containers
  });
  const budgetMapContainer = document.getElementById(
    "THINKING_BUDGET_MAP_container"
  );
  if (budgetMapContainer) {
    budgetMapContainer.innerHTML = ""; // Clear budget map container
  } else {
    console.error("Critical: THINKING_BUDGET_MAP_container not found!");
    return; // Cannot proceed
  }

  // 2. Populate THINKING_MODELS and build the map
  if (Array.isArray(config.THINKING_MODELS)) {
    const container = document.getElementById("THINKING_MODELS_container");
    if (container) {
      config.THINKING_MODELS.forEach((modelName) => {
        if (modelName && typeof modelName === "string" && modelName.trim()) {
          const trimmedModelName = modelName.trim();
          const modelId = addArrayItemWithValue(
            "THINKING_MODELS",
            trimmedModelName
          );
          if (modelId) {
            modelIdMap[trimmedModelName] = modelId;
          } else {
            console.warn(
              `Failed to get modelId for THINKING_MODEL: '${trimmedModelName}'`
            );
          }
        } else {
          console.warn(`Invalid THINKING_MODEL entry found:`, modelName);
        }
      });
    } else {
      console.error("Critical: THINKING_MODELS_container not found!");
    }
  }

  // 3. Populate THINKING_BUDGET_MAP using the map
  let budgetItemsAdded = false;
  if (
    config.THINKING_BUDGET_MAP &&
    typeof config.THINKING_BUDGET_MAP === "object"
  ) {
    for (const [modelName, budgetValue] of Object.entries(
      config.THINKING_BUDGET_MAP
    )) {
      if (modelName && typeof modelName === "string") {
        const trimmedModelName = modelName.trim();
        const modelId = modelIdMap[trimmedModelName]; // Look up the ID
        if (modelId) {
          createAndAppendBudgetMapItem(trimmedModelName, budgetValue, modelId);
          budgetItemsAdded = true;
        } else {
          console.warn(
            `Budget map: Could not find model ID for '${trimmedModelName}'. Skipping budget item.`
          );
        }
      } else {
        console.warn(`Invalid key found in THINKING_BUDGET_MAP:`, modelName);
      }
    }
  }
  if (!budgetItemsAdded && budgetMapContainer) {
    budgetMapContainer.innerHTML =
      '<div class="text-gray-500 text-sm italic">Add a thinking model above and its budget will be linked automatically.</div>';
  }

  // Populate CUSTOM_HEADERS
  const customHeadersContainer = document.getElementById(
    "CUSTOM_HEADERS_container"
  );
  let customHeadersAdded = false;
  if (
    customHeadersContainer &&
    config.CUSTOM_HEADERS &&
    typeof config.CUSTOM_HEADERS === "object"
  ) {
    for (const [key, value] of Object.entries(config.CUSTOM_HEADERS)) {
      createAndAppendCustomHeaderItem(key, value);
      customHeadersAdded = true;
    }
  }
  if (!customHeadersAdded && customHeadersContainer) {
    customHeadersContainer.innerHTML =
      '<div class="text-gray-500 text-sm italic">Add custom request headers, e.g. X-Api-Key: your-key</div>';
  }

  // 4. Populate other array fields (excluding THINKING_MODELS and API_KEYS)
  const ERROR_RULE_KEYS = [
    "ERROR_RULES_WHITELIST",
    "ERROR_RULES_MODEL_LEVEL",
    "ERROR_RULES_GLOBAL_LEVEL",
  ];
  ERROR_RULE_KEYS.forEach((ruleKey) => {
    if (config[ruleKey] && Array.isArray(config[ruleKey])) {
      renderErrorRules(ruleKey, config[ruleKey]);
    } else {
      renderErrorRules(ruleKey, []);
    }
  });

  const disabledProxiesSet = new Set(
    Array.isArray(config.DISABLED_PROXIES)
      ? config.DISABLED_PROXIES.filter((p) => typeof p === "string").map((p) =>
          p.trim()
        )
      : []
  );

  for (const [key, value] of Object.entries(config)) {
    if (
      Array.isArray(value) &&
      key !== "THINKING_MODELS" &&
      key !== "API_KEYS" &&
      key !== "DISABLED_PROXIES" &&
      !ERROR_RULE_KEYS.includes(key)
    ) {
      const container = document.getElementById(`${key}_container`);
      if (container) {
        value.forEach((itemValue) => {
          if (typeof itemValue === "string") {
            if (key === "PROXIES") {
              const isEnabled = !disabledProxiesSet.has(itemValue.trim());
              addArrayItemWithValue(key, itemValue, isEnabled);
            } else {
              addArrayItemWithValue(key, itemValue);
            }
          } else {
            console.warn(`Invalid item found in array '${key}':`, itemValue);
          }
        });
      }
    }
  }

  // 4.1. API_KEYS special case: use pagination
  if (Array.isArray(config.API_KEYS)) {
    allApiKeys = config.API_KEYS.filter(key =>
      typeof key === "string" && key.trim() !== ""
    );
    filteredApiKeys = [...allApiKeys];
    currentApiKeyPage = 1;
    renderApiKeyPage();
    updateApiKeyPagination();
  }

  // 5. Populate non-array/non-budget fields
  for (const [key, value] of Object.entries(config)) {
    if (
      !Array.isArray(value) &&
      !(
        typeof value === "object" &&
        value !== null &&
        key === "THINKING_BUDGET_MAP"
      )
    ) {
      const element = document.getElementById(key);
      if (element) {
        if (element.type === "checkbox" && typeof value === "boolean") {
          element.checked = value;
        } else if (element.type !== "checkbox") {
          if (key === "LOG_LEVEL" && typeof value === "string") {
            element.value = value.toUpperCase();
          } else {
            element.value = value !== null && value !== undefined ? value : "";
          }
        }
      }
    }
  }

  // 6. Initialize upload provider
  const uploadProvider = document.getElementById("UPLOAD_PROVIDER");
  if (uploadProvider) {
    toggleProviderConfig(uploadProvider.value);
  }

  // Populate SAFETY_SETTINGS
  let safetyItemsAdded = false;
  if (safetySettingsContainer && Array.isArray(config.SAFETY_SETTINGS)) {
    config.SAFETY_SETTINGS.forEach((setting) => {
      if (
        setting &&
        typeof setting === "object" &&
        setting.category &&
        setting.threshold
      ) {
        addSafetySettingItem(setting.category, setting.threshold);
        safetyItemsAdded = true;
      } else {
        console.warn("Invalid safety setting item found:", setting);
      }
    });
  }
  if (safetySettingsContainer && !safetyItemsAdded) {
    safetySettingsContainer.innerHTML =
      '<div class="text-gray-500 text-sm italic">Define safety filter thresholds for models.</div>';
  }

  // --- Error log auto-delete fields ---
  const autoDeleteEnabledCheckbox = document.getElementById(
    "AUTO_DELETE_ERROR_LOGS_ENABLED"
  );
  const autoDeleteDaysSelect = document.getElementById(
    "AUTO_DELETE_ERROR_LOGS_DAYS"
  );

  if (autoDeleteEnabledCheckbox && autoDeleteDaysSelect) {
    autoDeleteEnabledCheckbox.checked = !!config.AUTO_DELETE_ERROR_LOGS_ENABLED; // ensure a boolean
    autoDeleteDaysSelect.value = config.AUTO_DELETE_ERROR_LOGS_DAYS || 7; // 7 days by default

    // Disable the dropdown according to the checkbox
    autoDeleteDaysSelect.disabled = !autoDeleteEnabledCheckbox.checked;

    // Add event listener
    autoDeleteEnabledCheckbox.addEventListener("change", function () {
      autoDeleteDaysSelect.disabled = !this.checked;
    });
  }
  // --- End: error log auto-delete fields ---

  // --- Request log auto-delete fields ---
  const autoDeleteRequestEnabledCheckbox = document.getElementById(
    "AUTO_DELETE_REQUEST_LOGS_ENABLED"
  );
  const autoDeleteRequestDaysSelect = document.getElementById(
    "AUTO_DELETE_REQUEST_LOGS_DAYS"
  );

  if (autoDeleteRequestEnabledCheckbox && autoDeleteRequestDaysSelect) {
    autoDeleteRequestEnabledCheckbox.checked =
      !!config.AUTO_DELETE_REQUEST_LOGS_ENABLED;
    autoDeleteRequestDaysSelect.value =
      config.AUTO_DELETE_REQUEST_LOGS_DAYS || 30;
    autoDeleteRequestDaysSelect.disabled =
      !autoDeleteRequestEnabledCheckbox.checked;

    autoDeleteRequestEnabledCheckbox.addEventListener("change", function () {
      autoDeleteRequestDaysSelect.disabled = !this.checked;
    });
  }
  // --- End: request log auto-delete fields ---

  // --- Fake streaming fields ---
  const fakeStreamEnabledCheckbox = document.getElementById(
    "FAKE_STREAM_ENABLED"
  );
  const geminiFakeStreamEnabledCheckbox = document.getElementById(
    "GEMINI_FAKE_STREAM_ENABLED"
  );
  const fakeStreamCheckFinishReasonCheckbox = document.getElementById(
    "FAKE_STREAM_CHECK_FINISH_REASON"
  );
  const fakeStreamWaitUpstreamCheckbox = document.getElementById(
    "FAKE_STREAM_WAIT_UPSTREAM_ENABLED"
  );
  const fakeStreamMaxWaitInput = document.getElementById(
    "FAKE_STREAM_MAX_WAIT_SECONDS"
  );
  const fakeStreamIntervalInput = document.getElementById(
    "FAKE_STREAM_EMPTY_DATA_INTERVAL_SECONDS"
  );
  const fakeStreamUpstreamStreamingCheckbox = document.getElementById(
    "FAKE_STREAM_UPSTREAM_STREAMING"
  );
  const fakeStreamStreamingTimeoutInput = document.getElementById(
    "FAKE_STREAM_STREAMING_TIMEOUT_SECONDS"
  );

  if (fakeStreamEnabledCheckbox) {
    fakeStreamEnabledCheckbox.checked = !!config.FAKE_STREAM_ENABLED;
  }
  if (geminiFakeStreamEnabledCheckbox) {
    geminiFakeStreamEnabledCheckbox.checked =
      !!config.GEMINI_FAKE_STREAM_ENABLED;
  }
  if (fakeStreamCheckFinishReasonCheckbox) {
    fakeStreamCheckFinishReasonCheckbox.checked =
      !!config.FAKE_STREAM_CHECK_FINISH_REASON;
  }
  if (fakeStreamWaitUpstreamCheckbox) {
    fakeStreamWaitUpstreamCheckbox.checked =
      !!config.FAKE_STREAM_WAIT_UPSTREAM_ENABLED;
  }
  if (fakeStreamMaxWaitInput) {
    fakeStreamMaxWaitInput.value = config.FAKE_STREAM_MAX_WAIT_SECONDS || 5;
  }
  if (fakeStreamIntervalInput) {
    fakeStreamIntervalInput.value =
      config.FAKE_STREAM_EMPTY_DATA_INTERVAL_SECONDS || 5;
  }
  if (fakeStreamUpstreamStreamingCheckbox) {
    fakeStreamUpstreamStreamingCheckbox.checked =
      !!config.FAKE_STREAM_UPSTREAM_STREAMING;
  }
  if (fakeStreamStreamingTimeoutInput) {
    fakeStreamStreamingTimeoutInput.value =
      config.FAKE_STREAM_STREAMING_TIMEOUT_SECONDS || 120;
  }
  // --- End: fake streaming fields ---

  // --- Proxy master switch UI state ---
  const proxiesEnabledCheckbox = document.getElementById("PROXIES_ENABLED");
  if (proxiesEnabledCheckbox) {
    proxiesEnabledCheckbox.checked = config.PROXIES_ENABLED !== false;
    updateProxiesEnabledUIState();
  }
}

/**
 * Handles the bulk addition of API keys from the modal input.
 */
function handleBulkAddApiKeys() {
  if (!apiKeyBulkInput || !apiKeyModal) return;

  const bulkText = apiKeyBulkInput.value;
  const extractedKeys = bulkText.match(API_KEY_REGEX) || [];

  // Merge existing and new keys, removing duplicates
  const combinedKeys = new Set([...allApiKeys, ...extractedKeys]);
  const uniqueKeys = Array.from(combinedKeys);

  // Update the global key array
  allApiKeys = uniqueKeys;
  
  // Update the filtered array
  const searchTerm = apiKeySearchInput ? apiKeySearchInput.value.toLowerCase() : "";
  if (!searchTerm) {
    filteredApiKeys = [...allApiKeys];
  } else {
    filteredApiKeys = allApiKeys.filter(key =>
      key.toLowerCase().includes(searchTerm)
    );
  }

  // Re-render the current page
  renderApiKeyPage();
  updateApiKeyPagination();

  closeModal(apiKeyModal);
  showNotification(`Added/updated ${uniqueKeys.length} unique keys`, "success");
}

/**
 * Handles searching/filtering of API keys in the list.
 */
function handleApiKeySearch() {
  if (!apiKeySearchInput) return;

  const searchTerm = apiKeySearchInput.value.toLowerCase();
  
  // Filter API keys
  if (!searchTerm) {
    filteredApiKeys = [...allApiKeys];
  } else {
    filteredApiKeys = allApiKeys.filter(key =>
      key.toLowerCase().includes(searchTerm)
    );
  }

  // Reset to the first page
  currentApiKeyPage = 1;
  
  // Re-render the current page
  renderApiKeyPage();
  updateApiKeyPagination();
}

/**
 * Render the API keys on the current page
 */
function renderApiKeyPage() {
  const apiKeyContainer = document.getElementById("API_KEYS_container");
  if (!apiKeyContainer) return;

  // Clear the container
  apiKeyContainer.innerHTML = "";

  // Work out the data range for the current page
  const startIndex = (currentApiKeyPage - 1) * API_KEYS_PER_PAGE;
  const endIndex = Math.min(startIndex + API_KEYS_PER_PAGE, filteredApiKeys.length);
  const pageKeys = filteredApiKeys.slice(startIndex, endIndex);

  // Render the keys on the current page
  pageKeys.forEach((key) => {
    addArrayItemWithValue("API_KEYS", key);
  });

  // Show a message if there are no keys
  if (pageKeys.length === 0) {
    const emptyMessage = document.createElement("div");
    emptyMessage.className = "text-gray-500 text-sm italic text-center py-4";
    emptyMessage.textContent = filteredApiKeys.length === 0 ?
      (allApiKeys.length === 0 ? "No API keys" : "No matching keys") :
      "No data on this page";
    apiKeyContainer.appendChild(emptyMessage);
  }
}

/**
 * Update the pagination controls
 */
function updateApiKeyPagination() {
  totalApiKeyPages = Math.max(1, Math.ceil(filteredApiKeys.length / API_KEYS_PER_PAGE));
  
  // Keep the current page in range
  if (currentApiKeyPage > totalApiKeyPages) {
    currentApiKeyPage = totalApiKeyPages;
  }

  const paginationContainer = document.getElementById("apiKeyPagination");
  if (!paginationContainer) return;

  // Hide pagination if there is only one page or no data
  if (totalApiKeyPages <= 1) {
    paginationContainer.style.display = "none";
    return;
  }

  paginationContainer.style.display = "flex";

  // Update the page info
  const pageInfo = document.getElementById("apiKeyPageInfo");
  if (pageInfo) {
    pageInfo.textContent = `Page ${currentApiKeyPage} of ${totalApiKeyPages} (${filteredApiKeys.length} keys)`;
  }

  // Update button states
  const prevBtn = document.getElementById("apiKeyPrevBtn");
  const nextBtn = document.getElementById("apiKeyNextBtn");
  
  if (prevBtn) {
    prevBtn.disabled = currentApiKeyPage <= 1;
    prevBtn.className = currentApiKeyPage <= 1 ?
      "px-3 py-1 rounded bg-gray-300 text-gray-500 cursor-not-allowed" :
      "px-3 py-1 rounded bg-blue-500 text-white hover:bg-blue-600 cursor-pointer";
  }
  
  if (nextBtn) {
    nextBtn.disabled = currentApiKeyPage >= totalApiKeyPages;
    nextBtn.className = currentApiKeyPage >= totalApiKeyPages ?
      "px-3 py-1 rounded bg-gray-300 text-gray-500 cursor-not-allowed" :
      "px-3 py-1 rounded bg-blue-500 text-white hover:bg-blue-600 cursor-pointer";
  }
}

/**
 * Go to a given page
 */
function goToApiKeyPage(page) {
  if (page < 1 || page > totalApiKeyPages) return;
  
  currentApiKeyPage = page;
  renderApiKeyPage();
  updateApiKeyPagination();
}

/**
 * Previous page
 */
function prevApiKeyPage() {
  if (currentApiKeyPage > 1) {
    goToApiKeyPage(currentApiKeyPage - 1);
  }
}

/**
 * Next page
 */
function nextApiKeyPage() {
  if (currentApiKeyPage < totalApiKeyPages) {
    goToApiKeyPage(currentApiKeyPage + 1);
  }
}

/**
 * Handles the bulk deletion of API keys based on input from the modal.
 */
async function handleBulkDeleteApiKeys() {
  if (!bulkDeleteApiKeyInput || !bulkDeleteApiKeyModal) return;

  const bulkText = bulkDeleteApiKeyInput.value;
  if (!bulkText.trim()) {
    showNotification("Paste the API keys to delete", "warning");
    return;
  }

  const keysToDelete = await toKeyIds(bulkText.match(API_KEY_REGEX) || []);

  if (keysToDelete.size === 0) {
    showNotification("No valid API key format found in the input", "warning");
    return;
  }

  // Remove matching keys from allApiKeys
  let deleteCount = 0;
  allApiKeys = allApiKeys.filter(key => {
    if (keysToDelete.has(key)) {
      deleteCount++;
      return false;
    }
    return true;
  });

  // Update the filtered array
  const searchTerm = apiKeySearchInput ? apiKeySearchInput.value.toLowerCase() : "";
  if (!searchTerm) {
    filteredApiKeys = [...allApiKeys];
  } else {
    filteredApiKeys = allApiKeys.filter(key =>
      key.toLowerCase().includes(searchTerm)
    );
  }

  // Re-render the current page
  renderApiKeyPage();
  updateApiKeyPagination();

  closeModal(bulkDeleteApiKeyModal);

  if (deleteCount > 0) {
    showNotification(`Deleted ${deleteCount} matching keys`, "success");
  } else {
    showNotification("None of the keys you entered are in the list", "info");
  }
  bulkDeleteApiKeyInput.value = "";
}

/**
 * Handles the bulk addition of proxies from the modal input.
 */
function handleBulkAddProxies() {
  const proxyContainer = document.getElementById("PROXIES_container");
  if (!proxyBulkInput || !proxyContainer || !proxyModal) return;

  const bulkText = proxyBulkInput.value;
  const extractedProxies = bulkText.match(PROXY_REGEX) || [];

  // Record each proxy's enabled state first so rebuilding the DOM does not lose it
  const existingStateMap = new Map();
  const currentProxyItems = proxyContainer.querySelectorAll(
    `.${ARRAY_ITEM_CLASS}`
  );
  const currentProxies = [];
  currentProxyItems.forEach((item) => {
    const input = item.querySelector(`.${ARRAY_INPUT_CLASS}`);
    const toggle = item.querySelector(".proxy-enable-toggle");
    const val = input ? input.value.trim() : "";
    if (val) {
      currentProxies.push(val);
      existingStateMap.set(val, toggle ? toggle.checked : true);
    }
  });

  const combinedProxies = new Set([...currentProxies, ...extractedProxies]);
  const uniqueProxies = Array.from(combinedProxies);

  proxyContainer.innerHTML = ""; // Clear existing items

  uniqueProxies.forEach((proxy) => {
    const isEnabled = existingStateMap.has(proxy)
      ? existingStateMap.get(proxy)
      : true;
    addArrayItemWithValue("PROXIES", proxy, isEnabled);
  });

  closeModal(proxyModal);
  showNotification(`Added/updated ${uniqueProxies.length} unique proxies`, "success");
}

/**
 * Handles the bulk deletion of proxies based on input from the modal.
 */
function handleBulkDeleteProxies() {
  const proxyContainer = document.getElementById("PROXIES_container");
  if (!bulkDeleteProxyInput || !proxyContainer || !bulkDeleteProxyModal) return;

  const bulkText = bulkDeleteProxyInput.value;
  if (!bulkText.trim()) {
    showNotification("Paste the proxy addresses to delete", "warning");
    return;
  }

  const proxiesToDelete = new Set(bulkText.match(PROXY_REGEX) || []);

  if (proxiesToDelete.size === 0) {
    showNotification("No valid proxy address format found in the input", "warning");
    return;
  }

  const proxyItems = proxyContainer.querySelectorAll(`.${ARRAY_ITEM_CLASS}`);
  let deleteCount = 0;

  proxyItems.forEach((item) => {
    const input = item.querySelector(`.${ARRAY_INPUT_CLASS}`);
    if (input && proxiesToDelete.has(input.value)) {
      item.remove();
      deleteCount++;
    }
  });

  closeModal(bulkDeleteProxyModal);

  if (deleteCount > 0) {
    showNotification(`Deleted ${deleteCount} matching proxies`, "success");
  } else {
    showNotification("None of the proxies you entered are in the list", "info");
  }
  bulkDeleteProxyInput.value = "";
}

/**
 * Handles the bulk addition of Vertex Express API keys from the modal input.
 */
function handleBulkAddVertexApiKeys() {
  const vertexApiKeyContainer = document.getElementById(
    "VERTEX_API_KEYS_container"
  );
  if (!vertexApiKeyBulkInput || !vertexApiKeyContainer || !vertexApiKeyModal) {
    return;
  }

  const bulkText = vertexApiKeyBulkInput.value;
  const extractedKeys = bulkText.match(VERTEX_API_KEY_REGEX) || [];

  const currentKeyInputs = vertexApiKeyContainer.querySelectorAll(
    `.${ARRAY_INPUT_CLASS}.${SENSITIVE_INPUT_CLASS}`
  );
  let currentKeys = Array.from(currentKeyInputs)
    .map((input) => {
      return input.hasAttribute("data-real-value")
        ? input.getAttribute("data-real-value")
        : input.value;
    })
    .filter((key) => key && key.trim() !== "" && key !== MASKED_VALUE);

  const combinedKeys = new Set([...currentKeys, ...extractedKeys]);
  const uniqueKeys = Array.from(combinedKeys);

  vertexApiKeyContainer.innerHTML = ""; // Clear existing items

  uniqueKeys.forEach((key) => {
    addArrayItemWithValue("VERTEX_API_KEYS", key); // VERTEX_API_KEYS are sensitive
  });

  // Ensure new sensitive inputs are masked
  const newKeyInputs = vertexApiKeyContainer.querySelectorAll(
    `.${ARRAY_INPUT_CLASS}.${SENSITIVE_INPUT_CLASS}`
  );
  newKeyInputs.forEach((input) => {
    if (configForm && typeof initializeSensitiveFields === "function") {
      const focusoutEvent = new Event("focusout", {
        bubbles: true,
        cancelable: true,
      });
      input.dispatchEvent(focusoutEvent);
    }
  });

  closeModal(vertexApiKeyModal);
  showNotification(
    `Added/updated ${uniqueKeys.length} unique Vertex keys`,
    "success"
  );
  vertexApiKeyBulkInput.value = "";
}

/**
 * Handles the bulk deletion of Vertex Express API keys based on input from the modal.
 */
async function handleBulkDeleteVertexApiKeys() {
  const vertexApiKeyContainer = document.getElementById(
    "VERTEX_API_KEYS_container"
  );
  if (
    !bulkDeleteVertexApiKeyInput ||
    !vertexApiKeyContainer ||
    !bulkDeleteVertexApiKeyModal
  ) {
    return;
  }

  const bulkText = bulkDeleteVertexApiKeyInput.value;
  if (!bulkText.trim()) {
    showNotification("Paste the Vertex Express API keys to delete", "warning");
    return;
  }

  const keysToDelete = await toKeyIds(bulkText.match(VERTEX_API_KEY_REGEX) || []);

  if (keysToDelete.size === 0) {
    showNotification(
      "No valid Vertex Express API key format found in the input",
      "warning"
    );
    return;
  }

  const keyItems = vertexApiKeyContainer.querySelectorAll(
    `.${ARRAY_ITEM_CLASS}`
  );
  let deleteCount = 0;

  keyItems.forEach((item) => {
    const input = item.querySelector(
      `.${ARRAY_INPUT_CLASS}.${SENSITIVE_INPUT_CLASS}`
    );
    const realValue =
      input &&
      (input.hasAttribute("data-real-value")
        ? input.getAttribute("data-real-value")
        : input.value);
    if (realValue && keysToDelete.has(realValue)) {
      item.remove();
      deleteCount++;
    }
  });

  closeModal(bulkDeleteVertexApiKeyModal);

  if (deleteCount > 0) {
    showNotification(
      `Deleted ${deleteCount} matching Vertex keys`,
      "success"
    );
  } else {
    showNotification("None of the Vertex keys you entered are in the list", "info");
  }
  bulkDeleteVertexApiKeyInput.value = "";
}

/**
 * Switches the active configuration tab.
 * @param {string} tabId - The ID of the tab to switch to.
 */
function switchTab(tabId) {
  console.log(`Switching to tab: ${tabId}`);

  // Styles for selected and unselected states
  const activeStyle =
    "background-color: #3b82f6 !important; color: #ffffff !important; border: 2px solid #2563eb !important; box-shadow: 0 4px 12px -2px rgba(59, 130, 246, 0.4), 0 2px 6px -1px rgba(59, 130, 246, 0.2) !important; transform: translateY(-2px) !important; font-weight: 600 !important;";
  const inactiveStyle =
    "background-color: #f8fafc !important; color: #64748b !important; border: 2px solid #e2e8f0 !important; box-shadow: 0 1px 3px 0 rgba(0, 0, 0, 0.1) !important; font-weight: 500 !important; transform: none !important;";

  // Update tab button states
  const tabButtons = document.querySelectorAll(".tab-btn");
  console.log(`Found ${tabButtons.length} tab buttons`);

  tabButtons.forEach((button) => {
    const buttonTabId = button.getAttribute("data-tab");
    if (buttonTabId === tabId) {
      // Active: set inline styles directly
      button.classList.add("active");
      button.removeAttribute("style");
      console.log(`Applied active style to button: ${buttonTabId}`);
    } else {
      // Inactive: set inline styles directly
      button.classList.remove("active");
      button.removeAttribute("style");
      console.log(`Applied inactive style to button: ${buttonTabId}`);
    }
  });

  // Update the content area
  const sections = document.querySelectorAll(".config-section");
  sections.forEach((section) => {
    if (section.id === `${tabId}-section`) {
      section.classList.add("active");
    } else {
      section.classList.remove("active");
    }
  });
}

/**
 * Toggles the visibility of configuration sections for different upload providers.
 * @param {string} provider - The selected upload provider.
 */
function toggleProviderConfig(provider) {
  const providerConfigs = document.querySelectorAll(".provider-config");
  providerConfigs.forEach((config) => {
    if (config.getAttribute("data-provider") === provider) {
      config.classList.add("active");
    } else {
      config.classList.remove("active");
    }
  });
}

/**
 * Creates and appends an input field for an array item.
 * @param {string} key - The configuration key for the array.
 * @param {string} value - The initial value for the input field.
 * @param {boolean} isSensitive - Whether the input is for sensitive data.
 * @param {string|null} modelId - Optional model ID for thinking models.
 * @returns {HTMLInputElement} The created input element.
 */
function createArrayInput(key, value, isSensitive, modelId = null) {
  const input = document.createElement("input");
  input.type = "text";
  input.name = `${key}[]`; // Used for form submission if not handled by JS
  input.value = value;
  let inputClasses = `${ARRAY_INPUT_CLASS} flex-grow px-3 py-2 border-none rounded-l-md focus:outline-none form-input-themed`;
  if (isSensitive) {
    inputClasses += ` ${SENSITIVE_INPUT_CLASS}`;
  }
  input.className = inputClasses;
  if (modelId) {
    input.setAttribute("data-model-id", modelId);
    input.placeholder = "Thinking model name";
  }
  return input;
}

/**
 * Creates a generate token button for allowed tokens.
 * @returns {HTMLButtonElement} The created button element.
 */
function createGenerateTokenButton() {
  const generateBtn = document.createElement("button");
  generateBtn.type = "button";
  generateBtn.className =
    "generate-btn px-2 py-2 text-gray-500 hover:text-primary-600 focus:outline-none rounded-r-md bg-gray-100 hover:bg-gray-200 transition-colors";
  generateBtn.innerHTML = '<i class="fas fa-dice"></i>';
  generateBtn.title = "Generate random token";
  // Event listener will be added via delegation in DOMContentLoaded
  return generateBtn;
}

/**
 * Creates a remove button for an array item.
 * @returns {HTMLButtonElement} The created button element.
 */
function createRemoveButton() {
  const removeBtn = document.createElement("button");
  removeBtn.type = "button";
  removeBtn.className =
    "remove-btn text-gray-400 hover:text-red-500 focus:outline-none transition-colors duration-150";
  removeBtn.innerHTML = '<i class="fas fa-trash-alt"></i>';
  removeBtn.title = "Delete";
  // Event listener will be added via delegation in DOMContentLoaded
  return removeBtn;
}

/**
 * Creates a proxy status icon for displaying proxy check status.
 * @returns {HTMLSpanElement} The status icon element.
 */
function createProxyStatusIcon() {
  const statusIcon = document.createElement("span");
  statusIcon.className = "proxy-status-icon px-2 py-2 text-gray-400";
  statusIcon.innerHTML = '<i class="fas fa-question-circle" title="Not checked"></i>';
  statusIcon.setAttribute("data-status", "unknown");
  return statusIcon;
}

/**
 * Creates a proxy check button for individual proxy checking.
 * @returns {HTMLButtonElement} The check button element.
 */
function createProxyCheckButton() {
  const checkBtn = document.createElement("button");
  checkBtn.type = "button";
  checkBtn.className =
    "proxy-check-btn px-2 py-2 text-blue-500 hover:text-blue-700 focus:outline-none transition-colors duration-150 rounded-r-md";
  checkBtn.innerHTML = '<i class="fas fa-globe"></i>';
  checkBtn.title = "Check this proxy";
  
  // Add click event listener
  checkBtn.addEventListener("click", function(e) {
    e.preventDefault();
    e.stopPropagation();
    const inputElement = this.closest('.flex').querySelector('.array-input');
    if (inputElement && inputElement.value.trim()) {
      checkSingleProxy(inputElement.value.trim(), this);
    } else {
      showNotification("Enter a proxy address first", "warning");
    }
  });
  
  return checkBtn;
}

/**
 * Adds a new item to an array configuration section (e.g., API_KEYS, ALLOWED_TOKENS).
 * This function is typically called by a "+" button.
 * @param {string} key - The configuration key for the array (e.g., 'API_KEYS').
 */
function addArrayItem(key) {
  const container = document.getElementById(`${key}_container`);
  if (!container) return;

  const newItemValue = ""; // New items start empty
  const modelId = addArrayItemWithValue(key, newItemValue); // This adds the DOM element

  if (key === "THINKING_MODELS" && modelId) {
    createAndAppendBudgetMapItem(newItemValue, -1, modelId); // Default budget -1
  }
}

/**
 * Update the proxy list's visual cue according to the master switch
 */
function updateProxiesEnabledUIState() {
  const proxiesEnabledCheckbox = document.getElementById("PROXIES_ENABLED");
  const hint = document.getElementById("proxiesDisabledHint");
  const listSection = document.getElementById("proxiesListSection");
  if (!proxiesEnabledCheckbox) return;

  const enabled = proxiesEnabledCheckbox.checked;
  if (hint) {
    hint.classList.toggle("hidden", enabled);
  }
  if (listSection) {
    listSection.classList.toggle("opacity-75", !enabled);
  }
}

/**
 * Create the enable/disable switch for one proxy
 * @param {boolean} isEnabled - Whether it starts enabled
 * @param {HTMLElement} inputWrapper - Input row wrapper, used to keep the greyed-out style in sync
 * @returns {HTMLElement} Switch container element
 */
function createProxyEnableToggle(isEnabled, inputWrapper) {
  const toggleId = `proxy_toggle_${generateUUID()}`;
  const wrapper = document.createElement("div");
  wrapper.className = "proxy-row-toggle-wrap mr-1 select-none";
  wrapper.title = isEnabled ? "Proxy enabled (click to disable)" : "Proxy disabled (click to enable)";

  const checkbox = document.createElement("input");
  checkbox.type = "checkbox";
  checkbox.id = toggleId;
  checkbox.checked = isEnabled !== false;
  checkbox.className =
    "proxy-enable-toggle proxy-row-toggle-checkbox absolute block w-5 h-5 rounded-full bg-white border-4 appearance-none cursor-pointer";

  const label = document.createElement("label");
  label.htmlFor = toggleId;
  label.className =
    "proxy-row-toggle-label block overflow-hidden h-5 rounded-full cursor-pointer";

  const syncVisualState = () => {
    const active = checkbox.checked;
    wrapper.title = active
      ? "Proxy enabled (click to disable)"
      : "Proxy disabled (click to enable)";
    if (inputWrapper) {
      inputWrapper.classList.toggle("proxy-item-disabled", !active);
    }
  };

  checkbox.addEventListener("change", syncVisualState);
  syncVisualState();

  wrapper.appendChild(checkbox);
  wrapper.appendChild(label);
  return wrapper;
}

/**
 * Adds an array item with a specific value to the DOM.
 * This is used both for initially populating the form and for adding new items.
 * @param {string} key - The configuration key (e.g., 'API_KEYS', 'THINKING_MODELS').
 * @param {string} value - The value for the array item.
 * @param {boolean} [isEnabled=true] - Whether the item is enabled (used for PROXIES).
 * @returns {string|null} The generated modelId if it's a thinking model, otherwise null.
 */
function addArrayItemWithValue(key, value, isEnabled = true) {
  const container = document.getElementById(`${key}_container`);
  if (!container) return null;

  const isThinkingModel = key === "THINKING_MODELS";
  const isAllowedToken = key === "ALLOWED_TOKENS";
  const isVertexApiKey = key === "VERTEX_API_KEYS"; // added check
  const isProxy = key === "PROXIES"; // added proxy check
  const isSensitive = key === "API_KEYS" || isAllowedToken || isVertexApiKey; // updated sensitive check
  const modelId = isThinkingModel ? generateUUID() : null;

  const arrayItem = document.createElement("div");
  arrayItem.className = `${ARRAY_ITEM_CLASS} flex items-center mb-2 gap-2`;
  if (isThinkingModel) {
    arrayItem.setAttribute("data-model-id", modelId);
  }

  const inputWrapper = document.createElement("div");
  inputWrapper.className =
    "flex items-center flex-grow rounded-md focus-within:border-blue-500 focus-within:ring focus-within:ring-blue-500 focus-within:ring-opacity-50";
  // Apply light theme border directly via style

  const input = createArrayInput(
    key,
    value,
    isSensitive,
    isThinkingModel ? modelId : null
  );
  inputWrapper.appendChild(input);

  if (isAllowedToken) {
    const generateBtn = createGenerateTokenButton();
    inputWrapper.appendChild(generateBtn);
  } else if (isProxy) {
    // Add status icon, check button and individual enable switch for proxies
    const proxyStatusIcon = createProxyStatusIcon();
    inputWrapper.appendChild(proxyStatusIcon);

    const proxyCheckBtn = createProxyCheckButton();
    inputWrapper.appendChild(proxyCheckBtn);

    const proxyToggle = createProxyEnableToggle(isEnabled, inputWrapper);
    inputWrapper.appendChild(proxyToggle);
  } else {
    // Ensure right-side rounding if no button is present
    input.classList.add("rounded-r-md");
  }

  const removeBtn = createRemoveButton();

  arrayItem.appendChild(inputWrapper);
  arrayItem.appendChild(removeBtn);
  container.appendChild(arrayItem);

  // Initialize sensitive field if applicable
  if (isSensitive && input.value) {
    if (configForm && typeof initializeSensitiveFields === "function") {
      const focusoutEvent = new Event("focusout", {
        bubbles: true,
        cancelable: true,
      });
      input.dispatchEvent(focusoutEvent);
    }
  }
  return isThinkingModel ? modelId : null;
}

/**
 * Creates and appends a DOM element for a thinking model's budget mapping.
 * @param {string} mapKey - The model name (key for the map).
 * @param {number|string} mapValue - The budget value.
 * @param {string} modelId - The unique ID of the corresponding thinking model.
 */
function createAndAppendBudgetMapItem(mapKey, mapValue, modelId) {
  const container = document.getElementById("THINKING_BUDGET_MAP_container");
  if (!container) {
    console.error(
      "Cannot add budget item: THINKING_BUDGET_MAP_container not found!"
    );
    return;
  }

  // If container currently only has the placeholder, clear it
  const placeholder = container.querySelector(".text-gray-500.italic");
  // Check if the only child is the placeholder before clearing
  if (
    placeholder &&
    container.children.length === 1 &&
    container.firstChild === placeholder
  ) {
    container.innerHTML = "";
  }

  const mapItem = document.createElement("div");
  mapItem.className = `${MAP_ITEM_CLASS} flex items-center mb-2 gap-2`;
  mapItem.setAttribute("data-model-id", modelId);

  const keyInput = document.createElement("input");
  keyInput.type = "text";
  keyInput.value = mapKey;
  keyInput.placeholder = "Model name (auto-linked)";
  keyInput.readOnly = true;
  keyInput.className = `${MAP_KEY_INPUT_CLASS} flex-grow px-3 py-2 border border-gray-300 rounded-md focus:outline-none bg-gray-100 text-gray-500`;
  keyInput.setAttribute("data-model-id", modelId);

  const valueInput = document.createElement("input");
  valueInput.type = "number";
  const intValue = parseInt(mapValue, 10);
  valueInput.value = isNaN(intValue) ? -1 : intValue;
  valueInput.placeholder = "Budget (integer)";
  valueInput.className = `${MAP_VALUE_INPUT_CLASS} w-24 px-3 py-2 border border-gray-300 rounded-md focus:outline-none focus:border-primary-500 focus:ring focus:ring-primary-200 focus:ring-opacity-50`;
  valueInput.min = -1;
  valueInput.max = 32767;
  valueInput.addEventListener("input", function () {
    let val = this.value.replace(/[^0-9-]/g, "");
    if (val !== "") {
      val = parseInt(val, 10);
      if (val < -1) val = -1;
      if (val > 32767) val = 32767;
    }
    this.value = val; // Corrected variable name
  });

  // Remove Button - Removed for budget map items
  // const removeBtn = document.createElement('button');
  // removeBtn.type = 'button';
  // removeBtn.className = 'remove-btn text-gray-600 cursor-not-allowed focus:outline-none'; // Kept original class for reference
  // removeBtn.innerHTML = '<i class="fas fa-trash-alt"></i>';
  // removeBtn.title = 'Delete from the model list above';
  // removeBtn.disabled = true;

  mapItem.appendChild(keyInput);
  mapItem.appendChild(valueInput);
  // mapItem.appendChild(removeBtn); // Do not append the remove button

  container.appendChild(mapItem);
}

/**
 * Adds a new custom header item to the DOM.
 */
function addCustomHeaderItem() {
  createAndAppendCustomHeaderItem("", "");
}

/**
 * Creates and appends a DOM element for a custom header.
 * @param {string} key - The header key.
 * @param {string} value - The header value.
 */
function createAndAppendCustomHeaderItem(key, value) {
  const container = document.getElementById("CUSTOM_HEADERS_container");
  if (!container) {
    console.error(
      "Cannot add custom header: CUSTOM_HEADERS_container not found!"
    );
    return;
  }

  const placeholder = container.querySelector(".text-gray-500.italic");
  if (
    placeholder &&
    container.children.length === 1 &&
    container.firstChild === placeholder
  ) {
    container.innerHTML = "";
  }

  const headerItem = document.createElement("div");
  headerItem.className = `${CUSTOM_HEADER_ITEM_CLASS} flex items-center mb-2 gap-2`;

  const keyInput = document.createElement("input");
  keyInput.type = "text";
  keyInput.value = key;
  keyInput.placeholder = "Header Name";
  keyInput.className = `${CUSTOM_HEADER_KEY_INPUT_CLASS} flex-grow px-3 py-2 border border-gray-300 rounded-md focus:outline-none bg-gray-100 text-gray-500`;

  const valueInput = document.createElement("input");
  valueInput.type = "text";
  valueInput.value = value;
  valueInput.placeholder = "Header Value";
  valueInput.className = `${CUSTOM_HEADER_VALUE_INPUT_CLASS} flex-grow px-3 py-2 border border-gray-300 rounded-md focus:outline-none focus:border-primary-500 focus:ring focus:ring-primary-200 focus:ring-opacity-50`;

  const removeBtn = createRemoveButton();
  removeBtn.addEventListener("click", () => {
    headerItem.remove();
    if (container.children.length === 0) {
      container.innerHTML =
        '<div class="text-gray-500 text-sm italic">Add custom request headers, e.g. X-Api-Key: your-key</div>';
    }
  });

  headerItem.appendChild(keyInput);
  headerItem.appendChild(valueInput);
  headerItem.appendChild(removeBtn);

  container.appendChild(headerItem);
}

/**
 * Collects all data from the configuration form.
 * @returns {object} An object containing all configuration data.
 */
function collectFormData() {
  const formData = {};

  // Handle plain inputs and selects
  const inputsAndSelects = document.querySelectorAll(
    'input[type="text"], input[type="number"], input[type="password"], select, textarea'
  );
  inputsAndSelects.forEach((element) => {
    if (
      element.name &&
      !element.name.includes("[]") &&
      !element.closest(".array-container") &&
      !element.closest(`.${MAP_ITEM_CLASS}`) &&
      !element.closest(`.${SAFETY_SETTING_ITEM_CLASS}`)
    ) {
      if (element.type === "number") {
        formData[element.name] = parseFloat(element.value);
      } else if (
        element.classList.contains(SENSITIVE_INPUT_CLASS) &&
        element.hasAttribute("data-real-value")
      ) {
        formData[element.name] = element.getAttribute("data-real-value");
      } else {
        formData[element.name] = element.value;
      }
    }
  });

  const checkboxes = document.querySelectorAll('input[type="checkbox"]');
  checkboxes.forEach((checkbox) => {
    if (
      !checkbox.name ||
      checkbox.closest(".array-container") ||
      checkbox.classList.contains("proxy-enable-toggle")
    ) {
      return;
    }
    formData[checkbox.name] = checkbox.checked;
  });

  const arrayContainers = document.querySelectorAll(".array-container");
  arrayContainers.forEach((container) => {
    const key = container.id.replace("_container", "");
    
    // API_KEYS special case: use the global array, not DOM elements
    if (key === "API_KEYS") {
      formData[key] = allApiKeys.filter(
        (value) => value && value.trim() !== "" && value !== MASKED_VALUE
      );
      return;
    }

    // PROXIES special case: collect both enabled and disabled proxies
    if (key === "PROXIES") {
      const proxiesList = [];
      const disabledProxiesSet = new Set();
      const proxyItems = container.querySelectorAll(`.${ARRAY_ITEM_CLASS}`);
      proxyItems.forEach((item) => {
        const input = item.querySelector(`.${ARRAY_INPUT_CLASS}`);
        const toggle = item.querySelector(".proxy-enable-toggle");
        const val = input ? input.value.trim() : "";
        if (val && val !== MASKED_VALUE) {
          proxiesList.push(val);
          if (toggle && !toggle.checked) {
            disabledProxiesSet.add(val);
          }
        }
      });
      formData["PROXIES"] = proxiesList;
      formData["DISABLED_PROXIES"] = Array.from(disabledProxiesSet);
      return;
    }
    
    const arrayInputs = container.querySelectorAll(`.${ARRAY_INPUT_CLASS}`);
    formData[key] = Array.from(arrayInputs)
      .map((input) => {
        if (
          input.classList.contains(SENSITIVE_INPUT_CLASS) &&
          input.hasAttribute("data-real-value")
        ) {
          return input.getAttribute("data-real-value");
        }
        return input.value;
      })
      .filter(
        (value) => value && value.trim() !== "" && value !== MASKED_VALUE
      ); // Ensure MASKED_VALUE is also filtered if not handled
  });

  const budgetMapContainer = document.getElementById(
    "THINKING_BUDGET_MAP_container"
  );
  if (budgetMapContainer) {
    formData["THINKING_BUDGET_MAP"] = {};
    const mapItems = budgetMapContainer.querySelectorAll(`.${MAP_ITEM_CLASS}`);
    mapItems.forEach((item) => {
      const keyInput = item.querySelector(`.${MAP_KEY_INPUT_CLASS}`);
      const valueInput = item.querySelector(`.${MAP_VALUE_INPUT_CLASS}`);
      if (keyInput && valueInput && keyInput.value.trim() !== "") {
        const budgetValue = parseInt(valueInput.value, 10);
        formData["THINKING_BUDGET_MAP"][keyInput.value.trim()] = isNaN(
          budgetValue
        )
          ? -1
          : budgetValue;
      }
    });
  }

  const customHeadersContainer = document.getElementById(
    "CUSTOM_HEADERS_container"
  );
  if (customHeadersContainer) {
    formData["CUSTOM_HEADERS"] = {};
    const customHeaderItems = customHeadersContainer.querySelectorAll(
      `.${CUSTOM_HEADER_ITEM_CLASS}`
    );
    customHeaderItems.forEach((item) => {
      const keyInput = item.querySelector(`.${CUSTOM_HEADER_KEY_INPUT_CLASS}`);
      const valueInput = item.querySelector(
        `.${CUSTOM_HEADER_VALUE_INPUT_CLASS}`
      );
      if (keyInput && valueInput && keyInput.value.trim() !== "") {
        formData["CUSTOM_HEADERS"][keyInput.value.trim()] =
          valueInput.value.trim();
      }
    });
  }

  if (safetySettingsContainer) {
    formData["SAFETY_SETTINGS"] = [];
    const settingItems = safetySettingsContainer.querySelectorAll(
      `.${SAFETY_SETTING_ITEM_CLASS}`
    );
    settingItems.forEach((item) => {
      const categorySelect = item.querySelector(".safety-category-select");
      const thresholdSelect = item.querySelector(".safety-threshold-select");
      if (
        categorySelect &&
        thresholdSelect &&
        categorySelect.value &&
        thresholdSelect.value
      ) {
        formData["SAFETY_SETTINGS"].push({
          category: categorySelect.value,
          threshold: thresholdSelect.value,
        });
      }
    });
  }

  // --- Collect error classification rules ---
  const ERROR_RULE_KEYS_COLLECT = [
    "ERROR_RULES_WHITELIST",
    "ERROR_RULES_MODEL_LEVEL",
    "ERROR_RULES_GLOBAL_LEVEL",
  ];
  ERROR_RULE_KEYS_COLLECT.forEach((ruleKey) => {
    formData[ruleKey] = collectErrorRules(ruleKey);
  });

  // --- Collect error log auto-delete settings ---
  const autoDeleteEnabledCheckbox = document.getElementById(
    "AUTO_DELETE_ERROR_LOGS_ENABLED"
  );
  if (autoDeleteEnabledCheckbox) {
    formData["AUTO_DELETE_ERROR_LOGS_ENABLED"] =
      autoDeleteEnabledCheckbox.checked;
  }

  const autoDeleteDaysSelect = document.getElementById(
    "AUTO_DELETE_ERROR_LOGS_DAYS"
  );
  if (autoDeleteDaysSelect) {
    // If the checkbox is unchecked, the days should not be submitted, or a default/invalid value could be sent,
    // but the backend should only care about DAYS when ENABLED is true.
    // Always collect it here; the backend handles it.
    formData["AUTO_DELETE_ERROR_LOGS_DAYS"] = parseInt(
      autoDeleteDaysSelect.value,
      10
    );
  }
  // --- End: collect error log auto-delete settings ---

  // --- Collect request log auto-delete settings ---
  const autoDeleteRequestEnabledCheckbox = document.getElementById(
    "AUTO_DELETE_REQUEST_LOGS_ENABLED"
  );
  if (autoDeleteRequestEnabledCheckbox) {
    formData["AUTO_DELETE_REQUEST_LOGS_ENABLED"] =
      autoDeleteRequestEnabledCheckbox.checked;
  }

  const autoDeleteRequestDaysSelect = document.getElementById(
    "AUTO_DELETE_REQUEST_LOGS_DAYS"
  );
  if (autoDeleteRequestDaysSelect) {
    formData["AUTO_DELETE_REQUEST_LOGS_DAYS"] = parseInt(
      autoDeleteRequestDaysSelect.value,
      10
    );
  }
  // --- End: collect request log auto-delete settings ---

  // --- Collect fake streaming settings ---
  const fakeStreamEnabledCheckbox = document.getElementById(
    "FAKE_STREAM_ENABLED"
  );
  if (fakeStreamEnabledCheckbox) {
    formData["FAKE_STREAM_ENABLED"] = fakeStreamEnabledCheckbox.checked;
  }
  const geminiFakeStreamEnabledCheckbox = document.getElementById(
    "GEMINI_FAKE_STREAM_ENABLED"
  );
  if (geminiFakeStreamEnabledCheckbox) {
    formData["GEMINI_FAKE_STREAM_ENABLED"] =
      geminiFakeStreamEnabledCheckbox.checked;
  }
  const fakeStreamCheckFinishReasonCheckbox = document.getElementById(
    "FAKE_STREAM_CHECK_FINISH_REASON"
  );
  if (fakeStreamCheckFinishReasonCheckbox) {
    formData["FAKE_STREAM_CHECK_FINISH_REASON"] =
      fakeStreamCheckFinishReasonCheckbox.checked;
  }
  const fakeStreamWaitUpstreamCheckbox = document.getElementById(
    "FAKE_STREAM_WAIT_UPSTREAM_ENABLED"
  );
  if (fakeStreamWaitUpstreamCheckbox) {
    formData["FAKE_STREAM_WAIT_UPSTREAM_ENABLED"] =
      fakeStreamWaitUpstreamCheckbox.checked;
  }
  const fakeStreamMaxWaitInput = document.getElementById(
    "FAKE_STREAM_MAX_WAIT_SECONDS"
  );
  if (fakeStreamMaxWaitInput) {
    formData["FAKE_STREAM_MAX_WAIT_SECONDS"] = parseInt(
      fakeStreamMaxWaitInput.value,
      10
    );
  }
  const fakeStreamIntervalInput = document.getElementById(
    "FAKE_STREAM_EMPTY_DATA_INTERVAL_SECONDS"
  );
  if (fakeStreamIntervalInput) {
    formData["FAKE_STREAM_EMPTY_DATA_INTERVAL_SECONDS"] = parseInt(
      fakeStreamIntervalInput.value,
      10
    );
  }
  const fakeStreamUpstreamStreamingCheckbox = document.getElementById(
    "FAKE_STREAM_UPSTREAM_STREAMING"
  );
  if (fakeStreamUpstreamStreamingCheckbox) {
    formData["FAKE_STREAM_UPSTREAM_STREAMING"] =
      fakeStreamUpstreamStreamingCheckbox.checked;
  }
  const fakeStreamStreamingTimeoutInput = document.getElementById(
    "FAKE_STREAM_STREAMING_TIMEOUT_SECONDS"
  );
  if (fakeStreamStreamingTimeoutInput) {
    formData["FAKE_STREAM_STREAMING_TIMEOUT_SECONDS"] = parseInt(
      fakeStreamStreamingTimeoutInput.value,
      10
    );
  }
  // --- End: collect fake streaming settings ---

  return formData;
}

/**
 * Stops the scheduler task on the server.
 */
async function stopScheduler() {
  try {
    const response = await fetch("/api/scheduler/stop", { method: "POST" });
    if (!response.ok) {
      console.warn(`Failed to stop scheduled tasks: ${response.status}`);
    } else {
      console.log("Scheduled tasks stopped");
    }
  } catch (error) {
    console.error("Error calling the stop scheduled tasks API:", error);
  }
}

/**
 * Starts the scheduler task on the server.
 */
async function startScheduler() {
  try {
    const response = await fetch("/api/scheduler/start", { method: "POST" });
    if (!response.ok) {
      console.warn(`Failed to start scheduled tasks: ${response.status}`);
    } else {
      console.log("Scheduled tasks started");
    }
  } catch (error) {
    console.error("Error calling the start scheduled tasks API:", error);
  }
}

/**
 * Validate the syntax of error classification rules in JSON view
 * @returns {{ valid: boolean, error?: string }}
 */
function validateErrorRulesBeforeSave() {
  const ruleMeta = [
    { key: "ERROR_RULES_WHITELIST", label: "Whitelisted error types" },
    { key: "ERROR_RULES_MODEL_LEVEL", label: "Model-level error types" },
    { key: "ERROR_RULES_GLOBAL_LEVEL", label: "Global error types" },
  ];

  for (const { key, label } of ruleMeta) {
    const jsonContainer = document.getElementById(`ruleJsonContainer_${key}`);
    const isJsonView = jsonContainer && !jsonContainer.classList.contains("hidden");
    if (isJsonView) {
      const jsonTextarea = document.getElementById(`ruleJson_${key}`);
      const rawJson = jsonTextarea ? jsonTextarea.value.trim() : "";
      if (rawJson) {
        try {
          const parsed = JSON.parse(rawJson);
          if (!Array.isArray(parsed)) {
            return {
              valid: false,
              error: `${label}: JSON must be an array [ {...} ]`,
            };
          }
        } catch (err) {
          return {
            valid: false,
            error: `${label}: invalid JSON syntax: ${err.message}`,
          };
        }
      }
    }
  }
  return { valid: true };
}

/**
 * Saves the current configuration to the server.
 */
async function saveConfig() {
  if (!isConfigLoaded) {
    showNotification("Settings are still loading or failed to load; saving is disabled to prevent data loss", "warning");
    return;
  }
  if (isConfigSaving) {
    return;
  }

  const ruleValidation = validateErrorRulesBeforeSave();
  if (!ruleValidation.valid) {
    showNotification(ruleValidation.error, "error");
    return;
  }

  isConfigSaving = true;
  updateConfigActionButtonsState("saving");

  try {
    const formData = collectFormData();

    showNotification("Saving settings...", "info");

    // 1. Stop scheduled tasks
    await stopScheduler();

    const response = await fetch("/api/config", {
      method: "PUT",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(formData),
    });

    if (!response.ok) {
      const errorData = await response.json();
      throw new Error(
        errorData.detail || `HTTP error! status: ${response.status}`
      );
    }

    const result = await response.json();

    // Centered saveStatus message removed

    showNotification("Settings saved", "success");

    // 3. Start new scheduled tasks
    await startScheduler();
  } catch (error) {
    console.error("Failed to save settings:", error);
    // If saving fails, still try to restart scheduled tasks, just in case
    await startScheduler();
    // Centered saveStatus message removed

    showNotification("Failed to save settings: " + error.message, "error");
  } finally {
    isConfigSaving = false;
    updateConfigActionButtonsState(isConfigLoaded ? "ready" : "error");
  }
}

/**
 * Initiates the configuration reset process by showing a confirmation modal.
 * @param {Event} [event] - The click event, if triggered by a button.
 */
function resetConfig(event) {
  // Stop event propagation and default behavior
  if (event) {
    event.preventDefault();
    event.stopPropagation();
  }

  if (!isConfigLoaded || isConfigSaving) {
    showNotification("Settings are still loading or an operation is in progress; please wait", "warning");
    return;
  }

  console.log(
    "resetConfig called. Event target:",
    event ? event.target.id : "No event"
  );

  // Ensure modal is shown only if the event comes from the reset button
  if (
    !event ||
    event.target.id === "resetBtn" ||
    (event.currentTarget && event.currentTarget.id === "resetBtn")
  ) {
    if (resetConfirmModal) {
      openModal(resetConfirmModal);
    } else {
      console.error(
        "Reset confirmation modal not found! Falling back to default confirm."
      );
      if (confirm("Reset all settings? This restores the default values.")) {
        executeReset();
      }
    }
  }
}

/**
 * Executes the actual configuration reset after confirmation.
 */
async function executeReset() {
  if (isConfigSaving) return;
  isConfigSaving = true;
  updateConfigActionButtonsState("resetting");

  try {
    showNotification("Resetting settings...", "info");

    // 1. Stop scheduled tasks
    await stopScheduler();
    const response = await fetch("/api/config/reset", { method: "POST" });
    if (!response.ok) {
      throw new Error(`HTTP error! status: ${response.status}`);
    }
    const config = await response.json();
    populateForm(config);
    // Re-initialize masking for sensitive fields after reset
    if (configForm && typeof initializeSensitiveFields === "function") {
      const sensitiveFields = configForm.querySelectorAll(
        `.${SENSITIVE_INPUT_CLASS}`
      );
      sensitiveFields.forEach((field) => {
        if (field.type === "password") {
          if (field.value) field.setAttribute("data-real-value", field.value);
        } else if (
          field.type === "text" ||
          field.tagName.toLowerCase() === "textarea"
        ) {
          const focusoutEvent = new Event("focusout", {
            bubbles: true,
            cancelable: true,
          });
          field.dispatchEvent(focusoutEvent);
        }
      });
    }
    isConfigLoaded = true;
    showNotification("Settings reset to defaults", "success");

    // 3. Start new scheduled tasks
    await startScheduler();
  } catch (error) {
    console.error("Failed to reset settings:", error);
    showNotification("Failed to reset settings: " + error.message, "error");
    // If reset fails, still try to restart scheduled tasks
    await startScheduler();
  } finally {
    isConfigSaving = false;
    updateConfigActionButtonsState(isConfigLoaded ? "ready" : "error");
  }
}

/**
 * Displays a notification message to the user.
 * @param {string} message - The message to display.
 * @param {string} [type='info'] - The type of notification ('info', 'success', 'error', 'warning').
 */
/**
 * Refreshes the configuration smoothly without reloading the whole page.
 * @param {HTMLButtonElement} [button] - The button that triggered the refresh (to show loading state).
 */
async function refreshPage(button) {
  if (isConfigSaving) return;
  const icon = button ? button.querySelector("i") : null;
  if (button) {
    button.classList.add("loading");
    button.disabled = true;
  }
  if (icon) icon.classList.add("fa-spin");

  try {
    await initConfig();
  } finally {
    if (icon) icon.classList.remove("fa-spin");
    if (button) {
      button.classList.remove("loading");
      button.disabled = false;
    }
  }
}

/**
 * Scrolls the page to the top.
 */
function scrollToTop() {
  window.scrollTo({ top: 0, behavior: "smooth" });
}

/**
 * Scrolls the page to the bottom.
 */
function scrollToBottom() {
  window.scrollTo({ top: document.body.scrollHeight, behavior: "smooth" });
}

/**
 * Toggles the visibility of scroll-to-top/bottom buttons based on scroll position.
 */
function toggleScrollButtons() {
  const scrollButtons = document.querySelector(".scroll-buttons");
  if (scrollButtons) {
    scrollButtons.style.display = window.scrollY > 200 ? "flex" : "none";
  }
}

/**
 * Generates a random token string.
 * @returns {string} A randomly generated token.
 */
function generateRandomToken() {
  const characters =
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_";
  const length = 48;
  let result = "sk-";
  for (let i = 0; i < length; i++) {
    result += characters.charAt(Math.floor(Math.random() * characters.length));
  }
  return result;
}

/**
 * Adds a new safety setting item to the DOM.
 * @param {string} [category=''] - The initial category for the setting.
 * @param {string} [threshold=''] - The initial threshold for the setting.
 */
function addSafetySettingItem(category = "", threshold = "") {
  const container = document.getElementById("SAFETY_SETTINGS_container");
  if (!container) {
    console.error(
      "Cannot add safety setting: SAFETY_SETTINGS_container not found!"
    );
    return;
  }

  // Clear the container if it only holds the placeholder
  const placeholder = container.querySelector(".text-gray-500.italic");
  if (
    placeholder &&
    container.children.length === 1 &&
    container.firstChild === placeholder
  ) {
    container.innerHTML = "";
  }

  const harmCategories = [
    "HARM_CATEGORY_HARASSMENT",
    "HARM_CATEGORY_HATE_SPEECH",
    "HARM_CATEGORY_SEXUALLY_EXPLICIT",
    "HARM_CATEGORY_DANGEROUS_CONTENT",
    "HARM_CATEGORY_CIVIC_INTEGRITY", // add or remove as needed
  ];
  const harmThresholds = [
    "BLOCK_NONE",
    "BLOCK_LOW_AND_ABOVE",
    "BLOCK_MEDIUM_AND_ABOVE",
    "BLOCK_ONLY_HIGH",
    "OFF", // add or remove per the Google API docs
  ];

  const settingItem = document.createElement("div");
  settingItem.className = `${SAFETY_SETTING_ITEM_CLASS} flex items-center mb-2 gap-2`;

  const categorySelect = document.createElement("select");
  categorySelect.className =
    "safety-category-select flex-grow px-3 py-2 rounded-md focus:outline-none focus:border-primary-500 focus:ring focus:ring-primary-200 focus:ring-opacity-50 form-select-themed";
  harmCategories.forEach((cat) => {
    const option = document.createElement("option");
    option.value = cat;
    option.textContent = cat.replace("HARM_CATEGORY_", "");
    if (cat === category) option.selected = true;
    categorySelect.appendChild(option);
  });

  const thresholdSelect = document.createElement("select");
  thresholdSelect.className =
    "safety-threshold-select w-48 px-3 py-2 rounded-md focus:outline-none focus:border-primary-500 focus:ring focus:ring-primary-200 focus:ring-opacity-50 form-select-themed";
  harmThresholds.forEach((thr) => {
    const option = document.createElement("option");
    option.value = thr;
    option.textContent = thr.replace("BLOCK_", "").replace("_AND_ABOVE", "+");
    if (thr === threshold) option.selected = true;
    thresholdSelect.appendChild(option);
  });

  const removeBtn = document.createElement("button");
  removeBtn.type = "button";
  removeBtn.className =
    "remove-btn text-gray-400 hover:text-red-500 focus:outline-none transition-colors duration-150";
  removeBtn.innerHTML = '<i class="fas fa-trash-alt"></i>';
  removeBtn.title = "Delete this setting";
  // Event listener for removeBtn is now handled by event delegation in DOMContentLoaded

  settingItem.appendChild(categorySelect);
  settingItem.appendChild(thresholdSelect);
  settingItem.appendChild(removeBtn);

  container.appendChild(settingItem);
}

// --- Model Helper Functions ---
async function fetchModels() {
  if (cachedModelsList) {
    return cachedModelsList;
  }
  try {
    showNotification("Loading model list from /api/config/ui/models...", "info");
    const response = await fetch("/api/config/ui/models");
    if (!response.ok) {
      const errorData = await response.text();
      throw new Error(`HTTP error ${response.status}: ${errorData}`);
    }
    const responseData = await response.json(); // Changed variable name to responseData
    // The backend returns an object like: { object: "list", data: [{id: "m1"}, {id: "m2"}], success: true }
    if (
      responseData &&
      responseData.success &&
      Array.isArray(responseData.data)
    ) {
      cachedModelsList = responseData.data; // Use responseData.data
      showNotification("Model list loaded", "success");
      return cachedModelsList;
    } else {
      console.error("Invalid model list format received:", responseData);
      throw new Error("Invalid model list format or unsuccessful request");
    }
  } catch (error) {
    console.error("Failed to load model list:", error);
    showNotification(`Failed to load model list: ${error.message}`, "error");
    cachedModelsList = []; // Avoid repeated fetches on error for this session, or set to null to retry
    return [];
  }
}

function renderModelsInModal() {
  if (!modelHelperListContainer) return;
  if (!cachedModelsList) {
    modelHelperListContainer.innerHTML =
      '<p class="text-gray-400 text-sm italic">Model list not loaded yet.</p>';
    return;
  }

  const searchTerm = modelHelperSearchInput.value.toLowerCase();
  const filteredModels = cachedModelsList.filter((model) =>
    model.id.toLowerCase().includes(searchTerm)
  );

  modelHelperListContainer.innerHTML = ""; // Clear previous items

  if (filteredModels.length === 0) {
    modelHelperListContainer.innerHTML =
      '<p class="text-gray-400 text-sm italic">No matching models.</p>';
    return;
  }

  filteredModels.forEach((model) => {
    const modelItemElement = document.createElement("button");
    modelItemElement.type = "button";
    modelItemElement.textContent = model.id;
    modelItemElement.className =
      "block w-full text-left px-4 py-2 rounded-md hover:bg-blue-100 focus:bg-blue-100 focus:outline-none transition-colors text-gray-700 hover:text-gray-800";
    // Add any other classes for styling, e.g., from existing modals or array items

    modelItemElement.addEventListener("click", () =>
      handleModelSelection(model.id)
    );
    modelHelperListContainer.appendChild(modelItemElement);
  });
}

async function openModelHelperModal() {
  if (!currentModelHelperTarget) {
    console.error("Model helper target not set.");
    showNotification("Cannot open the model helper: no target set", "error");
    return;
  }

  await fetchModels(); // Ensure models are loaded
  renderModelsInModal(); // Render them (handles empty/error cases internally)

  if (modelHelperTitleElement) {
    if (
      currentModelHelperTarget.type === "input" &&
      currentModelHelperTarget.target
    ) {
      const label = document.querySelector(
        `label[for="${currentModelHelperTarget.target.id}"]`
      );
      modelHelperTitleElement.textContent = label
        ? `Select a model for "${label.textContent.trim()}"`
        : "Select a model";
    } else if (currentModelHelperTarget.type === "array") {
      modelHelperTitleElement.textContent = `Add a model to ${currentModelHelperTarget.targetKey}`;
    } else {
      modelHelperTitleElement.textContent = "Select a model";
    }
  }
  if (modelHelperSearchInput) modelHelperSearchInput.value = ""; // Clear search on open
  if (modelHelperModal) openModal(modelHelperModal);
}

function handleModelSelection(selectedModelId) {
  if (!currentModelHelperTarget) return;

  if (
    currentModelHelperTarget.type === "input" &&
    currentModelHelperTarget.target
  ) {
    const inputElement = currentModelHelperTarget.target;
    inputElement.value = selectedModelId;
    // If the input is a sensitive field, dispatch focusout to trigger masking behavior if needed
    if (inputElement.classList.contains(SENSITIVE_INPUT_CLASS)) {
      const event = new Event("focusout", { bubbles: true, cancelable: true });
      inputElement.dispatchEvent(event);
    }
    // Dispatch input event for any other listeners
    inputElement.dispatchEvent(new Event("input", { bubbles: true }));
  } else if (
    currentModelHelperTarget.type === "array" &&
    currentModelHelperTarget.targetKey
  ) {
    const modelId = addArrayItemWithValue(
      currentModelHelperTarget.targetKey,
      selectedModelId
    );
    if (currentModelHelperTarget.targetKey === "THINKING_MODELS" && modelId) {
      // Automatically add corresponding budget map item with default budget 0
      createAndAppendBudgetMapItem(selectedModelId, -1, modelId);
    }
  }

  if (modelHelperModal) closeModal(modelHelperModal);
  currentModelHelperTarget = null; // Reset target
}

// -- End Model Helper Functions --

// -- Proxy Check Functions --

/**
 * Check whether a single proxy is available
 * @param {string} proxy - Proxy address
 * @param {HTMLElement} buttonElement - Button element that triggered the check
 */
async function checkSingleProxy(proxy, buttonElement) {
  const statusIcon = buttonElement.parentElement.querySelector('.proxy-status-icon');
  const originalButtonContent = buttonElement.innerHTML;
  
  try {
    // Set the UI to checking
    buttonElement.innerHTML = '<i class="fas fa-spinner fa-spin"></i>';
    buttonElement.disabled = true;
    if (statusIcon) {
      statusIcon.className = "proxy-status-icon px-2 py-2 text-blue-500";
      statusIcon.innerHTML = '<i class="fas fa-spinner fa-spin" title="Checking..."></i>';
      statusIcon.setAttribute("data-status", "checking");
    }
    
    const response = await fetch('/api/config/proxy/check', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        proxy: proxy,
        use_cache: true
      })
    });
    
    if (!response.ok) {
      throw new Error(`Check request failed: ${response.status}`);
    }
    
    const result = await response.json();
    updateProxyStatus(statusIcon, result);
    
    // Notify the check result
    if (result.is_available) {
      showNotification(`Proxy available (${result.response_time}s)`, "success");
    } else {
      showNotification(`Proxy unavailable: ${result.error_message}`, "error");
    }
    
  } catch (error) {
    console.error('Proxy check failed:', error);
    if (statusIcon) {
      statusIcon.className = "proxy-status-icon px-2 py-2 text-red-500";
      statusIcon.innerHTML = '<i class="fas fa-times-circle" title="Check failed"></i>';
      statusIcon.setAttribute("data-status", "error");
    }
    showNotification(`Check failed: ${error.message}`, "error");
  } finally {
    // Restore the button state
    buttonElement.innerHTML = originalButtonContent;
    buttonElement.disabled = false;
  }
}

/**
 * Update the proxy status icon
 * @param {HTMLElement} statusIcon - Status icon element
 * @param {Object} result - Check result
 */
function updateProxyStatus(statusIcon, result) {
  if (!statusIcon) return;
  
  if (result.is_available) {
    statusIcon.className = "proxy-status-icon px-2 py-2 text-green-500";
    statusIcon.innerHTML = `<i class="fas fa-check-circle" title="Available (${result.response_time}s)"></i>`;
    statusIcon.setAttribute("data-status", "available");
  } else {
    statusIcon.className = "proxy-status-icon px-2 py-2 text-red-500";
    statusIcon.innerHTML = `<i class="fas fa-times-circle" title="Unavailable: ${esc(result.error_message)}"></i>`;
    statusIcon.setAttribute("data-status", "unavailable");
  }
}

/**
 * Check all proxies
 */
async function checkAllProxies() {
  const proxyContainer = document.getElementById("PROXIES_container");
  if (!proxyContainer) return;
  
  const proxyInputs = proxyContainer.querySelectorAll('.array-input');
  const proxies = Array.from(proxyInputs)
    .map(input => input.value.trim())
    .filter(proxy => proxy.length > 0);
  
  if (proxies.length === 0) {
    showNotification("No proxies to check", "warning");
    return;
  }
  
  // Open the check results modal
  const proxyCheckModal = document.getElementById("proxyCheckModal");
  if (proxyCheckModal) {
    openModal(proxyCheckModal);
    
    // Show progress
    const progressContainer = document.getElementById("proxyCheckProgress");
    const summaryContainer = document.getElementById("proxyCheckSummary");
    const resultsContainer = document.getElementById("proxyCheckResults");
    
    if (progressContainer) progressContainer.classList.remove("hidden");
    if (summaryContainer) summaryContainer.classList.add("hidden");
    if (resultsContainer) resultsContainer.innerHTML = "";
    
    // Update the total
    const totalCountElement = document.getElementById("totalCount");
    if (totalCountElement) totalCountElement.textContent = proxies.length;
    
    try {
      const response = await fetch('/api/config/proxy/check-all', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          proxies: proxies,
          use_cache: true,
          max_concurrent: 5
        })
      });
      
      if (!response.ok) {
        throw new Error(`Bulk check request failed: ${response.status}`);
      }
      
      const results = await response.json();
      displayProxyCheckResults(results);
      updateProxyStatusInList(results);
      
    } catch (error) {
      console.error('Bulk proxy check failed:', error);
      showNotification(`Bulk check failed: ${error.message}`, "error");
      if (resultsContainer) {
        resultsContainer.innerHTML = `<div class="text-red-500 text-center py-4">Check failed: ${esc(error.message)}</div>`;
      }
    } finally {
      // Hide progress
      if (progressContainer) progressContainer.classList.add("hidden");
    }
  }
}

/**
 * Show proxy check results
 * @param {Array} results - Array of check results
 */
function displayProxyCheckResults(results) {
  const summaryContainer = document.getElementById("proxyCheckSummary");
  const resultsContainer = document.getElementById("proxyCheckResults");
  const availableCountElement = document.getElementById("availableCount");
  const unavailableCountElement = document.getElementById("unavailableCount");
  const retryButton = document.getElementById("retryFailedProxiesBtn");
  
  if (!resultsContainer) return;
  
  // Tally the results
  const availableCount = results.filter(r => r.is_available).length;
  const unavailableCount = results.length - availableCount;
  
  // Update the summary
  if (availableCountElement) availableCountElement.textContent = availableCount;
  if (unavailableCountElement) unavailableCountElement.textContent = unavailableCount;
  if (summaryContainer) summaryContainer.classList.remove("hidden");
  
  // Show the retry button (if any proxy failed)
  if (retryButton) {
    if (unavailableCount > 0) {
      retryButton.classList.remove("hidden");
    } else {
      retryButton.classList.add("hidden");
    }
  }
  
  // Clear and fill in the results
  resultsContainer.innerHTML = "";
  
  results.forEach(result => {
    const resultItem = document.createElement("div");
    resultItem.className = `flex items-center justify-between p-3 border rounded-lg ${
      result.is_available ? 'border-green-200 bg-green-50' : 'border-red-200 bg-red-50'
    }`;
    
    const statusIcon = result.is_available ? 
      '<i class="fas fa-check-circle text-green-500"></i>' : 
      '<i class="fas fa-times-circle text-red-500"></i>';
    
    const responseTimeText = result.response_time ? 
      ` (${result.response_time}s)` : '';
    
    const errorText = result.error_message ? 
      `<span class="text-red-600 text-sm ml-2">${esc(result.error_message)}</span>` : '';
    
    resultItem.innerHTML = `
      <div class="flex items-center gap-3">
        ${statusIcon}
        <span class="font-mono text-sm">${esc(result.proxy)}</span>
        ${responseTimeText}
      </div>
      <div class="flex items-center">
        <span class="text-sm ${result.is_available ? 'text-green-700' : 'text-red-700'}">
          ${result.is_available ? 'Available' : 'Unavailable'}
        </span>
        ${errorText}
      </div>
    `;
    
    resultsContainer.appendChild(resultItem);
  });
}

/**
 * Update status icons in the proxy list from the check results
 * @param {Array} results - Array of check results
 */
function updateProxyStatusInList(results) {
  const proxyContainer = document.getElementById("PROXIES_container");
  if (!proxyContainer) return;
  
  results.forEach(result => {
    const proxyInputs = proxyContainer.querySelectorAll('.array-input');
    proxyInputs.forEach(input => {
      if (input.value.trim() === result.proxy) {
        const statusIcon = input.parentElement.querySelector('.proxy-status-icon');
        updateProxyStatus(statusIcon, result);
      }
    });
  });
}

// -- End Proxy Check Functions --

// ==========================================
// Error rules: visual and JSON view management
// ==========================================

/**
 * Render the visual table for a rule set
 * @param {string} ruleKey - Setting key of the rule set
 * @param {Array} rules - List of rules
 */
function renderErrorRules(ruleKey, rules) {
  const tableContainer = document.getElementById(`ruleTable_${ruleKey}`);
  const jsonTextarea = document.getElementById(`ruleJson_${ruleKey}`);
  if (!tableContainer) return;

  tableContainer.innerHTML = "";
  const validRules = Array.isArray(rules) ? rules : [];

  if (validRules.length === 0) {
    tableContainer.innerHTML = `
      <div class="no-rule-hint text-xs text-gray-400 italic py-2 px-3 border border-dashed border-gray-300 rounded-lg text-center">
        No rules yet. Click "+ Add rule" at the top right to create one
      </div>
    `;
  } else {
    validRules.forEach((rule) => {
      appendRuleRowElement(ruleKey, rule);
    });
  }

  if (jsonTextarea) {
    jsonTextarea.value = JSON.stringify(validRules, null, 2);
  }
}

/**
 * Create the visual row DOM for one rule
 */
function appendRuleRowElement(ruleKey, rule = {}) {
  const tableContainer = document.getElementById(`ruleTable_${ruleKey}`);
  if (!tableContainer) return;

  // Remove the empty-state message
  const hint = tableContainer.querySelector(".no-rule-hint");
  if (hint) hint.remove();

  const row = document.createElement("div");
  row.className =
    "rule-row bg-white/80 p-3 rounded-xl border border-gray-200/90 shadow-sm space-y-2.5 transition hover:border-blue-300";

  // Parse each field
  const statusCode =
    rule.status_code !== undefined && rule.status_code !== null
      ? rule.status_code
      : "";

  let containsStr = "";
  if (rule.contains) {
    containsStr = Array.isArray(rule.contains)
      ? rule.contains.join(" | ")
      : rule.contains;
  }

  let notContainsStr = "";
  if (rule.not_contains) {
    notContainsStr = Array.isArray(rule.not_contains)
      ? rule.not_contains.join(" | ")
      : rule.not_contains;
  }

  const regexStr = rule.regex || "";

  row.innerHTML = `
    <div class="grid grid-cols-1 md:grid-cols-12 gap-2 items-center">
      <div class="md:col-span-2">
        <label class="block text-[11px] font-medium text-gray-500 mb-0.5">HTTP status code</label>
        <input
          type="text"
          placeholder="e.g. 500 (empty means *)"
          value="${escapeHtml(String(statusCode))}"
          class="rule-status-code w-full px-2.5 py-1.5 rounded-lg text-xs font-mono form-input-themed"
        />
      </div>
      <div class="md:col-span-4">
        <label class="block text-[11px] font-medium text-gray-500 mb-0.5">Must contain (spaces count)</label>
        <input
          type="text"
          placeholder="e.g. Server disconnected"
          value="${escapeHtml(containsStr)}"
          class="rule-contains w-full px-2.5 py-1.5 rounded-lg text-xs form-input-themed"
          title="Separate multiple keywords with |; any spaces and special characters are allowed"
        />
      </div>
      <div class="md:col-span-3">
        <label class="block text-[11px] font-medium text-gray-500 mb-0.5">Exclude (no match if present)</label>
        <input
          type="text"
          placeholder="e.g. quota exceeded"
          value="${escapeHtml(notContainsStr)}"
          class="rule-not-contains w-full px-2.5 py-1.5 rounded-lg text-xs form-input-themed"
          title="Separate multiple excluded keywords with |"
        />
      </div>
      <div class="md:col-span-2">
        <label class="block text-[11px] font-medium text-gray-500 mb-0.5">Regular expression (optional)</label>
        <input
          type="text"
          placeholder="e.g. ^[0-9]+$"
          value="${escapeHtml(regexStr)}"
          class="rule-regex w-full px-2.5 py-1.5 rounded-lg text-xs font-mono form-input-themed"
        />
      </div>
      <div class="md:col-span-1 flex items-end justify-center pt-4 md:pt-0">
        <button
          type="button"
          class="text-red-500 hover:text-red-700 p-1.5 rounded-lg hover:bg-red-50 transition"
          title="Delete this rule"
          onclick="removeRuleRow(this, '${ruleKey}')"
        >
          <i class="fas fa-trash-alt text-sm"></i>
        </button>
      </div>
    </div>
  `;

  tableContainer.appendChild(row);
}

/**
 * UI: add a new rule row
 */
function addRuleRow(ruleKey) {
  appendRuleRowElement(ruleKey, {});
}

/**
 * UI: delete a rule row
 */
function removeRuleRow(buttonElement, ruleKey) {
  const row = buttonElement.closest(".rule-row");
  if (row) {
    row.remove();
  }
  const tableContainer = document.getElementById(`ruleTable_${ruleKey}`);
  if (tableContainer && tableContainer.querySelectorAll(".rule-row").length === 0) {
    tableContainer.innerHTML = `
      <div class="no-rule-hint text-xs text-gray-400 italic py-2 px-3 border border-dashed border-gray-300 rounded-lg text-center">
        No rules yet. Click "+ Add rule" at the top right to create one
      </div>
    `;
  }
}

/**
 * Collect the current rules (works safely from both table and JSON views)
 */
function collectErrorRules(ruleKey) {
  const jsonContainer = document.getElementById(`ruleJsonContainer_${ruleKey}`);
  const isJsonView = jsonContainer && !jsonContainer.classList.contains("hidden");

  // In JSON view, parse the JSON textarea first
  if (isJsonView) {
    const jsonTextarea = document.getElementById(`ruleJson_${ruleKey}`);
    const rawJson = jsonTextarea ? jsonTextarea.value.trim() : "";
    if (!rawJson) {
      return [];
    }
    try {
      const parsed = JSON.parse(rawJson);
      if (Array.isArray(parsed)) {
        return parsed;
      }
    } catch (err) {
      console.warn(`JSON parse error for ${ruleKey}, falling back to table view`, err);
    }
  }

  // Otherwise collect from the visual form rows
  const tableContainer = document.getElementById(`ruleTable_${ruleKey}`);
  if (!tableContainer) return [];

  const rows = tableContainer.querySelectorAll(".rule-row");
  const rules = [];

  rows.forEach((row) => {
    const statusInput = row.querySelector(".rule-status-code");
    const containsInput = row.querySelector(".rule-contains");
    const notContainsInput = row.querySelector(".rule-not-contains");
    const regexInput = row.querySelector(".rule-regex");

    const statusVal = statusInput ? statusInput.value.trim() : "";
    const containsVal = containsInput ? containsInput.value : "";
    const notContainsVal = notContainsInput ? notContainsInput.value : "";
    const regexVal = regexInput ? regexInput.value.trim() : "";

    const ruleObj = {};

    if (statusVal !== "" && statusVal !== "*") {
      const parsedCode = parseInt(statusVal, 10);
      ruleObj.status_code = isNaN(parsedCode) ? statusVal : parsedCode;
    }

    if (containsVal.trim() !== "") {
      const parts = containsVal.split("|").map((s) => s.trim()).filter(Boolean);
      ruleObj.contains = parts.length > 1 ? parts : containsVal;
    }

    if (notContainsVal.trim() !== "") {
      const parts = notContainsVal.split("|").map((s) => s.trim()).filter(Boolean);
      ruleObj.not_contains = parts.length > 1 ? parts : notContainsVal;
    }

    if (regexVal !== "") {
      ruleObj.regex = regexVal;
    }

    // Keep the rule as valid if any field is filled in
    if (Object.keys(ruleObj).length > 0) {
      rules.push(ruleObj);
    }
  });

  return rules;
}

/**
 * UI: toggle between visual table and JSON text
 */
function toggleRuleView(ruleKey) {
  const tableContainer = document.getElementById(`ruleTable_${ruleKey}`);
  const jsonContainer = document.getElementById(`ruleJsonContainer_${ruleKey}`);
  const toggleBtn = document.getElementById(`toggleJsonBtn_${ruleKey}`);
  const jsonTextarea = document.getElementById(`ruleJson_${ruleKey}`);

  if (!tableContainer || !jsonContainer || !toggleBtn || !jsonTextarea) return;

  const isCurrentlyTable = jsonContainer.classList.contains("hidden");

  if (isCurrentlyTable) {
    // Switch to JSON view: convert the table contents to JSON
    const currentRules = collectErrorRules(ruleKey);
    jsonTextarea.value = JSON.stringify(currentRules, null, 2);
    tableContainer.classList.add("hidden");
    jsonContainer.classList.remove("hidden");
    toggleBtn.innerHTML = '<i class="fas fa-table mr-1"></i>Back to form view';
  } else {
    // Back to form view: parse the JSON and re-render the table
    const rawJson = jsonTextarea.value.trim();
    if (rawJson) {
      try {
        const parsed = JSON.parse(rawJson);
        if (Array.isArray(parsed)) {
          renderErrorRules(ruleKey, parsed);
        } else {
          showNotification("JSON must be an array [ {...} ]", "warning");
          return;
        }
      } catch (e) {
        showNotification("Invalid JSON syntax: " + e.message, "error");
        return;
      }
    } else {
      renderErrorRules(ruleKey, []);
    }

    jsonContainer.classList.add("hidden");
    tableContainer.classList.remove("hidden");
    toggleBtn.innerHTML = '<i class="fas fa-code mr-1"></i>Switch to JSON editing';
  }
}

/**
 * HTML escape function
 */
function escapeHtml(string) {
  if (string === null || string === undefined) return "";
  return String(string)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

// Pasted real keys become the same opaque ids the server shows.
async function toKeyIds(keys) {
  if (!keys.length) return new Set();
  const response = await fetch("/api/security/key-ids", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ keys }),
  });
  return new Set((await response.json()).keys);
}
