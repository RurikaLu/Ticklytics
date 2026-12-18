document.addEventListener("DOMContentLoaded", function () {
    console.log("Ticklytics готов к работе");
});

function toggleCalendarForm(formId) {
    const forms = document.querySelectorAll(".calendar-add-form");
    const selectedForm = document.getElementById(formId);

    const isOpen = selectedForm.style.display === "block";

    forms.forEach(form => {
        form.style.display = "none";
    });

    if (!isOpen) {
        selectedForm.style.display = "block";
    }
}

function openRecordModal(record) {
    const modal = document.getElementById("record-modal");

    document.getElementById("modal-record-title").textContent =
        record.title;

    // Редактирование
    const editButton = document.getElementById("modal-edit-button");
    const editUrl = `/edit/${record.type}/${record.id}`;

    editButton.href = editUrl;
    editButton.onclick = function(event) {
        event.preventDefault();
        openEditModal(editUrl);
    };

    // Удаление
    document.getElementById("modal-delete-form").action =
        `/delete/${record.type}/${record.id}`;

    // Кнопка выполнения задачи
    const toggleForm = document.getElementById("modal-toggle-form");
    const toggleButton = toggleForm.querySelector("button");

    if (record.type === "task") {
        toggleForm.style.display = "block";
        toggleForm.action = `/toggle_task/${record.id}`;

        toggleButton.textContent =
            record.status === "Выполнена"
                ? "Вернуть в невыполненные"
                : "Отметить выполненной";
    } else {
        toggleForm.style.display = "none";
    }

    modal.style.display = "flex";
}

function closeRecordModal() {
    document.getElementById("record-modal").style.display = "none";
}

// Закрытие при нажатии вне окна
document.addEventListener("click", function(event) {
    const modal = document.getElementById("record-modal");

    if (event.target === modal) {
        closeRecordModal();
    }
});

function openEditModal(url) {
    const modal = document.getElementById("edit-modal");
    const body = document.getElementById("edit-modal-body");

    modal.style.display = "flex";
    body.innerHTML = "Загрузка формы...";

    fetch(url)
        .then(response => {
            if (!response.ok) {
                throw new Error("Не удалось загрузить форму");
            }
            return response.text();
        })
        .then(html => {
            const parser = new DOMParser();
            const doc = parser.parseFromString(html, "text/html");
            const editCard = doc.querySelector(".edit-card");

            if (!editCard) {
                throw new Error("Форма редактирования не найдена");
            }

            body.innerHTML = "";
            body.appendChild(editCard);

            const form = body.querySelector("form");

            // Явно указываем адрес, куда отправлять изменения
            form.action = url;

            form.addEventListener("submit", function(event) {
                event.preventDefault();

                const submitButton = form.querySelector(
                    'button[type="submit"]'
                );

                if (submitButton) {
                    submitButton.disabled = true;
                    submitButton.textContent = "Сохранение...";
                }

                fetch(url, {
                    method: "POST",
                    body: new FormData(form)
                })
                    .then(response => {
                        if (!response.ok) {
                            throw new Error("Ошибка сохранения");
                        }

                        closeEditModal();
                        window.location.reload();
                    })
                    .catch(error => {
                        console.error(error);
                        alert("Не удалось сохранить изменения. Попробуй ещё раз.");

                        if (submitButton) {
                            submitButton.disabled = false;
                            submitButton.textContent = "Сохранить изменения";
                        }
                    });
            });

            // Отмена должна закрывать окно, а не переводить на главную
            const cancelButton = body.querySelector(".cancel-button");

            if (cancelButton) {
                cancelButton.addEventListener("click", function(event) {
                    event.preventDefault();
                    closeEditModal();
                });
            }
        })
        .catch(error => {
            console.error(error);
            body.textContent = "Не удалось загрузить форму редактирования.";
        });
}

function closeEditModal() {
    document.getElementById("edit-modal").style.display = "none";
}