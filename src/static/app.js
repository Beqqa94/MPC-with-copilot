document.addEventListener("DOMContentLoaded", () => {
  const activitiesList = document.getElementById("activities-list");
  const activitySelect = document.getElementById("activity");
  const signupForm = document.getElementById("signup-form");
  const signupContainer = document.getElementById("signup-container");
  const messageDiv = document.getElementById("message");
  const authForms = document.getElementById("auth-forms");
  const accountInfo = document.getElementById("account-info");
  const accountName = document.getElementById("account-name");
  const authMessage = document.getElementById("auth-message");
  const loginForm = document.getElementById("login-form");
  const registerForm = document.getElementById("register-form");
  const logoutButton = document.getElementById("logout-button");
  let currentUser = null;

  function showMessage(element, text, type) {
    element.textContent = text;
    element.className = `message ${type}`;
    element.classList.remove("hidden");
  }

  function escapeHTML(value) {
    const element = document.createElement("span");
    element.textContent = value;
    return element.innerHTML
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function updateAccountView() {
    const loggedIn = currentUser !== null;
    authForms.classList.toggle("hidden", loggedIn);
    accountInfo.classList.toggle("hidden", !loggedIn);
    signupContainer.classList.toggle(
      "hidden",
      !loggedIn || currentUser.role !== "student"
    );
    if (loggedIn) {
      accountName.textContent = `${currentUser.name} (${currentUser.role})`;
    }
  }

  async function fetchActivities() {
    try {
      const response = await fetch("/activities");
      if (!response.ok) {
        throw new Error("Unable to load activities");
      }
      const activities = await response.json();
      activitiesList.innerHTML = "";
      activitySelect.innerHTML =
        '<option value="">-- Select an activity --</option>';

      Object.entries(activities).forEach(([name, details]) => {
        const activityCard = document.createElement("div");
        activityCard.className = "activity-card";

        const spotsLeft =
          details.max_participants - details.participant_count;
        const participantsHTML =
          currentUser?.role === "admin"
            ? details.participants.length > 0
              ? `<div class="participants-section">
                  <h5>Participants:</h5>
                  <ul class="participants-list">
                    ${details.participants
                      .map(
                        (email) =>
                          `<li><span class="participant-email">${escapeHTML(email)}</span><button class="delete-btn" data-activity="${name}" data-email="${escapeHTML(email)}" type="button">Remove</button></li>`
                      )
                      .join("")}
                  </ul>
                </div>`
              : "<p><em>No participants yet</em></p>"
            : currentUser?.role === "student" && details.is_registered
              ? `<p>You are registered for this activity. <button class="delete-btn" data-activity="${name}" type="button">Unregister</button></p>`
              : `<p><strong>Participants:</strong> ${details.participant_count}</p>`;

        activityCard.innerHTML = `
          <h4>${name}</h4>
          <p>${details.description}</p>
          <p><strong>Schedule:</strong> ${details.schedule}</p>
          <p><strong>Availability:</strong> ${spotsLeft} spots left</p>
          <div class="participants-container">${participantsHTML}</div>
        `;
        activitiesList.appendChild(activityCard);

        const option = document.createElement("option");
        option.value = name;
        option.textContent = name;
        activitySelect.appendChild(option);
      });

      document.querySelectorAll(".delete-btn").forEach((button) => {
        button.addEventListener("click", handleUnregister);
      });
    } catch (error) {
      activitiesList.textContent =
        "Failed to load activities. Please try again later.";
      console.error("Error fetching activities:", error);
    }
  }

  async function loadCurrentUser() {
    const response = await fetch("/auth/me");
    if (response.status === 401) {
      currentUser = null;
    } else if (response.ok) {
      currentUser = await response.json();
    } else {
      throw new Error("Unable to check the current account");
    }
    updateAccountView();
  }

  async function handleUnregister(event) {
    const button = event.currentTarget;
    const activity = button.getAttribute("data-activity");
    const email = button.getAttribute("data-email");
    const query = email ? `?email=${encodeURIComponent(email)}` : "";

    try {
      const response = await fetch(
        `/activities/${encodeURIComponent(activity)}/unregister${query}`,
        { method: "DELETE" }
      );
      const result = await response.json();
      if (!response.ok) {
        throw new Error(result.detail || "Unable to unregister");
      }
      showMessage(messageDiv, result.message, "success");
      await fetchActivities();
    } catch (error) {
      showMessage(messageDiv, error.message, "error");
      console.error("Error unregistering:", error);
    }
  }

  loginForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const payload = {
      email: document.getElementById("login-email").value,
      password: document.getElementById("login-password").value,
    };
    try {
      const response = await fetch("/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const result = await response.json();
      if (!response.ok) {
        throw new Error(result.detail || "Unable to log in");
      }
      currentUser = result;
      loginForm.reset();
      updateAccountView();
      showMessage(authMessage, "You are logged in.", "success");
      await fetchActivities();
    } catch (error) {
      showMessage(authMessage, error.message, "error");
      console.error("Error logging in:", error);
    }
  });

  registerForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const payload = {
      name: document.getElementById("register-name").value,
      email: document.getElementById("register-email").value,
      grade_level: document.getElementById("register-grade").value,
      password: document.getElementById("register-password").value,
    };
    try {
      const response = await fetch("/auth/register", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const result = await response.json();
      if (!response.ok) {
        throw new Error(result.detail || "Unable to create the account");
      }
      registerForm.reset();
      showMessage(authMessage, result.message, "success");
    } catch (error) {
      showMessage(authMessage, error.message, "error");
      console.error("Error creating account:", error);
    }
  });

  logoutButton.addEventListener("click", async () => {
    try {
      const response = await fetch("/auth/logout", { method: "POST" });
      if (!response.ok) {
        throw new Error("Unable to log out");
      }
      currentUser = null;
      updateAccountView();
      showMessage(authMessage, "You are logged out.", "success");
      await fetchActivities();
    } catch (error) {
      showMessage(authMessage, error.message, "error");
      console.error("Error logging out:", error);
    }
  });

  signupForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const activity = activitySelect.value;

    try {
      const response = await fetch(
        `/activities/${encodeURIComponent(activity)}/signup`,
        { method: "POST" }
      );
      const result = await response.json();
      if (!response.ok) {
        throw new Error(result.detail || "Unable to sign up");
      }
      showMessage(messageDiv, result.message, "success");
      signupForm.reset();
      await fetchActivities();
    } catch (error) {
      showMessage(messageDiv, error.message, "error");
      console.error("Error signing up:", error);
    }
  });

  loadCurrentUser()
    .then(fetchActivities)
    .catch((error) => {
      showMessage(authMessage, error.message, "error");
      console.error("Error loading account:", error);
      fetchActivities();
    });
});
