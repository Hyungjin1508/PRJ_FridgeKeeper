
const hostNameServerUrl = '/task/';

$(document).ready(function () {
    let edit = false;

    console.log('jquery is working!');
    $('#task-result').hide();

    fetchTasks();

    // 검색 기능
    $('#search').keyup(function () {
        const search = $('#search').val();

        if (!search) {
            $('#task-result').hide();
            $('#container').empty();
            return;
        }

        $.post(
            hostNameServerUrl + 'task-search.php',
            { search },
            function (response) {
                const tasks = typeof response === 'string'
                    ? JSON.parse(response)
                    : response;

                let template = '';

                tasks.forEach(task => {
                    template += `
                        <li taskId="${task.idx}">
                            <a href="#" class="task-item">
                                ${task.task_name}
                            </a>
                        </li>
                    `;
                });

                $('#task-result').show();
                $('#container').html(template);
            }
        );
    });

    // Task 등록 및 수정
    $('#task-form').submit(function (e) {
        e.preventDefault();

        const postData = {
            task_name: $('#name').val(),
            task_description: $('#description').val(),
            idx: $('#taskId').val()
        };

        const url = edit === false
            ? 'task-add.php'
            : 'task-edit.php';

        $.post(hostNameServerUrl + url, postData, function (response) {
            console.log(response);

            initForm();
            fetchTasks();
        });
    });

    // Task 목록 조회
    function fetchTasks() {
        $.ajax({
            url: hostNameServerUrl + 'tasks-list.php',
            type: 'GET',
            dataType: 'json',
            success: function (response) {
                if (response.result === 'ok') {
                    const list = response.tasks;
                    let template = '';

                    list.forEach(task => {
                        template += `
                            <tr taskId="${task.idx}">
                                <td>${task.idx}</td>
                                <td>
                                    <a href="#" class="task-item">
                                        ${task.task_name}
                                    </a>
                                </td>
                                <td>${task.task_description}</td>
                                <td>${task.task_datetime ?? ''}</td>
                                <td>
                                    <button class="task-delete btn btn-danger">
                                        Delete
                                    </button>
                                </td>
                            </tr>
                        `;
                    });

                    $('#tasks').html(template);

                    $('.user-name').remove();

                    $('.table-bordered').before(
                        "<p class='user-name'>" +
                        response.username + "님의 할일</p>"
                    );
                } else {
                    alert(response.msg);
                    window.location.href = '/login.html';
                }
            },
            error: function (xhr) {
                console.error('목록 조회 실패:', xhr.status);
            }
        });
    }

    // 입력 폼 초기화
    function initForm() {
        edit = false;
        $('#name').val('');
        $('#description').val('');
        $('#taskId').val('');
        $('#task-result').hide();
    }

    // 특정 Task 클릭 시 수정 폼에 불러오기
    $(document).on('click', '.task-item', function (e) {
        e.preventDefault();

        const idx = $(this).closest('[taskId]').attr('taskId');

        $.post(
            hostNameServerUrl + 'task-single.php',
            { idx },
            function (response) {
                const task = typeof response === 'string'
                    ? JSON.parse(response)
                    : response;

                if (!task) {
                    alert('할 일을 찾을 수 없습니다.');
                    return;
                }

                $('#name').val(task.task_name);
                $('#description').val(task.task_description);
                $('#taskId').val(task.idx);

                edit = true;
            }
        );
    });

    // Task 삭제
    $(document).on('click', '.task-delete', function (e) {
        e.preventDefault();

        if (!confirm('정말 삭제하시겠습니까?')) {
            return;
        }

        const idx = $(this).closest('tr').attr('taskId');

        $.post(
            hostNameServerUrl + 'task-delete.php',
            { idx },
            function (response) {
                alert(response);
                initForm();
                fetchTasks();
            }
        );
    });
});
